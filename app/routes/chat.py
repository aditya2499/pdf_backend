import json
import random
import time
import traceback
from flask import Blueprint, current_app, request, jsonify, Response, stream_with_context
from app.ai_engine.basic_mode import BasicMode, get_concept_dict
from app.ai_engine.conversation_model import start_chat_window, store_conversation_pair, dummy_stream_response
from app.utils.auth import login_required
from app.database.mongodb import MongoDB
from app.services.openai_service import OpenAIService
from app.database.queries import DatabaseQueries
from bson import ObjectId
from datetime import datetime
from enum import Enum
import logging

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)

class WindowType(Enum):
    BASIC = "basic"
    TEACH = "teach"

class WindowState(Enum):
    IDLE = "idle"
    USER_CONFIRMATION_TO_START = "user_confirmation_to_start"
    ONGOING_LESSON = "ongoing_lesson"

def stream_response(text_generator, lesson_plan_id=None, update_type='concept_group'):
    """
    Improved streaming function that sends smaller, more frequent chunks
    """
    buffer = ""
    word_buffer = ""
    last_yield_time = time.time()
    MIN_CHUNK_SIZE = 5  # Minimum characters before sending
    MAX_CHUNK_SIZE = 50  # Maximum characters in a chunk
    TIME_THRESHOLD = 0.05  # 50ms between chunks
    
    try:
        db = MongoDB.get_db()
        
        for chunk in text_generator:
            if chunk:
                current_app.logger.info(f"chunk received from openai: {chunk}")
                current_app.logger.info(f"buffer: {buffer}, word_buffer: {word_buffer},  last_yield_time: {last_yield_time}")
                # Handle special dictionary chunks (like meta_concept_input)
                if isinstance(chunk, dict):
                    if "meta_concept_input" in chunk:
                        print("meta_concept_input:", chunk["meta_concept_input"])
                        if lesson_plan_id:
                            db.lesson_plans.update_one(
                                {'_id': ObjectId(lesson_plan_id)},
                                {'$push': {'concept_group_conversation_history': chunk["meta_concept_input"]}}
                            )
                        continue
                
                # Accumulate text
                chunk_str = str(chunk)
                buffer += chunk_str
                word_buffer += chunk_str
                
                current_time = time.time()
                time_since_last = current_time - last_yield_time
                
                # Determine if we should yield
                should_yield = False
                chunk_to_send = ""
                
                # Check for natural boundaries
                if ' ' in word_buffer or '\n' in word_buffer or '.' in word_buffer:
                    # Find the last complete word
                    last_space = max(
                        word_buffer.rfind(' '),
                        word_buffer.rfind('\n'),
                        word_buffer.rfind('.'),
                        word_buffer.rfind(','),
                        word_buffer.rfind('!'),
                        word_buffer.rfind('?')
                    )
                    
                    if last_space > 0 and (
                        len(word_buffer[:last_space]) >= MIN_CHUNK_SIZE or
                        time_since_last >= TIME_THRESHOLD or
                        len(word_buffer) >= MAX_CHUNK_SIZE
                    ):
                        chunk_to_send = word_buffer[:last_space + 1]
                        word_buffer = word_buffer[last_space + 1:]
                        should_yield = True
                
                # Force yield if buffer is too large or too much time has passed
                elif len(word_buffer) >= MAX_CHUNK_SIZE or (
                    time_since_last >= TIME_THRESHOLD and len(word_buffer) > 0
                ):
                    chunk_to_send = word_buffer
                    word_buffer = ""
                    should_yield = True
                
                if should_yield and chunk_to_send:
                    current_app.logger.info(f"sending chuck to frontend: type: content and text: {chunk}")
                    yield f"data: {json.dumps({'type': 'content', 'text': chunk_to_send})}\n\n"
                    last_yield_time = current_time
        
        # Send any remaining content
        if word_buffer:
            current_app.logger.info(f"sending chuck to frontend: type: content and text: {word_buffer}")
            yield f"data: {json.dumps({'type': 'content', 'text': word_buffer})}\n\n"
        
        # Send completion signal
        current_app.logger.info(f"streaming completed")
        yield f"data: {json.dumps({'type': 'done'})}\n\n"
        
        return buffer  # Return accumulated text for saving
        
    except Exception as e:
        current_app.logger.error(f"Error in stream_response: {str(e)}")
        current_app.logger.error(traceback.format_exc())
        yield f"data: {json.dumps({'type': 'error', 'message': str(e)})}\n\n"
        raise

def extract_all_concepts_to_list(lesson_plan):
    if isinstance(lesson_plan, str):
        data = json.loads(lesson_plan)
    else:
        data = lesson_plan

    # Extract big picture
    big_picture = data.get('orientation', {}).get('big_picture', {})

    concept_groups = data.get('concept_groups', [])

    # Extract tying it all together
    tying_it_all_together = data.get('tying_it_all_together', {})
    return big_picture, concept_groups, tying_it_all_together


chat_bp = Blueprint('chat', __name__)

@chat_bp.route('/windows', methods=['POST'])
@login_required
def create_chat_window():
    """Create a new chat window for a session"""
    try:
        print("Creating a new chat window")
        data = request.json
        session_id = data.get('session_id')
        name = data.get('name', 'New Chat')
        window_type = data.get('window_type')
        
        if window_type not in [w.value for w in WindowType]:
            current_app.logger.error(f"Invalid window type: {window_type}")
            return jsonify({"error": "Invalid window type"}), 400

        if not session_id:
            current_app.logger.error("Session ID is required")
            return jsonify({"error": "Session ID is required"}), 400

        db = MongoDB.get_db()
        chat_window = {
            'session_id': session_id,
            'user_id': request.user['id'],
            'name': name,
            'created_at': datetime.utcnow(),
            'updated_at': datetime.utcnow(),
            'window_type': window_type,
            'last_response_id': "-1",
            'window_state': WindowState.IDLE.value,
            'lesson_plan_ids': [],
            'deep_learning_mode': False
        }
        result = db.chat_windows.insert_one(chat_window)
        chat_window['_id'] = str(result.inserted_id)
        current_app.logger.error(f"chat_window created with id: {chat_window['_id']}")

        return jsonify({"chat_window": chat_window}), 201

    except Exception as e:
        logging.error(f"Error creating chat window: {str(e)}")
        current_app.logger.error(traceback.format_exc())
        return jsonify({"error": str(e)}), 400


def create_chat_window_from_session(session_id, name, window_type, user_id=None, window_state=WindowState.IDLE.value):
    try:
        current_app.logger.error(f"Creating a new chat window for session: {session_id}")        
        
        if window_type not in [w.value for w in WindowType]:
            current_app.logger.error(f"Invalid window type: {window_type}")
            return jsonify({"error": "Invalid window type"}), 400

        if not session_id:
            current_app.logger.error("Session ID is required")
            return jsonify({"error": "Session ID is required"}), 400

        db = MongoDB.get_db()
        chat_window = {
            'session_id': session_id,
            'user_id': user_id,
            'name': name,
            'created_at': datetime.utcnow(),
            'updated_at': datetime.utcnow(),
            'window_type': window_type,
            'last_response_id': "-1",
            'lesson_plan_ids': [],
            'deep_learning_mode': False,
            'window_state': window_state,
        }

        result = db.chat_windows.insert_one(chat_window)
        chat_window['_id'] = str(result.inserted_id)
        current_app.logger.error(f"chat_window created from session with id: {chat_window['_id']} in session: {session_id}")
        return chat_window

    except Exception as e:
        logging.error(f"Error creating chat window: {str(e)}")
        current_app.logger.error(traceback.format_exc())
        raise e


def truncate_conversation_history(history, max_messages=5):
    """
    Truncates conversation history to manage token size while preserving context.
    Keeps the first message (system context) and last max_messages.
    """
    if len(history) <= max_messages + 1:  # +1 for the system message
        return history
    
    # Always keep the first message (system context)
    return [history[0]] + history[-(max_messages):]

@chat_bp.route('/messages', methods=['POST'])
@login_required
def send_message():

    deep_learnign_command = '/teach_me'
    """Send a new message in a chat window"""
    try:
        data = request.json
        window_id = data.get('window_id')
        question = data.get('content', "")
        selected_text = data.get('quote', "")  # Optional quote/reference (Selected text from the uploaded file)
        session_id = data.get('session_id')
        deep_learning_mode = data.get('deep_learning_mode', False)

        selected_text = "" if selected_text is None else selected_text

        if question.startswith(deep_learnign_command):
            deep_learning_mode = True
            # question = question.replace(deep_learnign_command, "").strip()
        
        current_app.logger.info(f"User sent a message in window: {window_id} \n question: {question} \n selected_text: {selected_text} \n session: {session_id}")

        if deep_learning_mode is False and (not window_id or not question):
            current_app.logger.error("Window ID and content are required in non deep learning mode")
            return jsonify({"error": "Window ID and content are required in non deep learning mode"}), 400

        db = MongoDB.get_db()
        
        # Verify chat window exists and belongs to user
        chat_window = db.chat_windows.find_one({
            '_id': ObjectId(window_id),
            'user_id': request.user['id']
        })

        if not chat_window:
            current_app.logger.error(f"Chat window {window_id} not found for user: {request.user['id']}")
            return jsonify({"error": "Chat window not found"}), 404
        
        
        window_state = chat_window['window_state']
        print("Current window_state: ", window_state)

        #
        if deep_learning_mode is True and window_state != WindowState.IDLE.value:
            current_app.logger.error("Deep learning mode is only available in idle state")
            return jsonify({"error": "Deep learning mode is only available in idle state"}), 400
        
        # we just ignore the deep learning mode if it is already enabled
        # if deep_learning_mode is True and chat_window['deep_learning_mode'] is True:
        #     return jsonify({"error": "Deep learning mode is already enabled"}), 400

        message = {
                'window_id': window_id,
                'user_id': request.user['id'],
                'content': question,
                'quote': selected_text,
                'role': 'user',
                'created_at': datetime.utcnow()
            }
        db.messages.insert_one(message)

        if deep_learning_mode is True and chat_window['deep_learning_mode'] is False:
            current_app.logger.info("activating the deep learning mode for chat window: {window_id}")
            chat_window['deep_learning_mode'] = True
            db.chat_windows.update_one(
                {'_id': ObjectId(window_id)},
                {'$set': {'deep_learning_mode': True}}
            )
            last_3_messages = list(db.messages.find({
                    'window_id': window_id
                }).sort('created_at', -1).limit(3))
            # get the last message
            user_message = last_3_messages[-1]
            question = user_message['content']
            selected_text = user_message['quote'] if "quote" in user_message else ""

            # print(f"--------------------------------user_message: {user_message}")
            current_app.logger.info(f"--------------------------------question: {question}")
            current_app.logger.info(f"--------------------------------selected_text: {selected_text}")
            

        
        # Get the file id from the session
        file_id = DatabaseQueries.get_session_by_id(session_id)['pdf_file_id']
        # current_app.logger.info(f"file_id: {file_id} attached to the session: {session_id}")

        file = DatabaseQueries.get_file_by_id(file_id)
        file_path = file['file_path']
        file_name = file['filename']

        # print(f"file_path: {file_path} \n file_name: {file_name}")

        if not file_id:
            current_app.logger.error(f"File not found for session: {session_id}")
            return jsonify({"error": "File not found"}), 404
        

        lesson_plan = None
        if window_state == WindowState.IDLE.value:
            if chat_window['deep_learning_mode'] is False:
                current_app.logger.info(f"In the normal conversation mode for window: {window_id}")
                last_6_messages = list(db.messages.find({
                    'window_id': window_id
                }).sort('created_at', 1).limit(6))
                # the last 2nd message is the user message
                # user_message = last_6_messages[-2]
                # user_message_content = user_message['content']
                # user_message_selected_text = user_message['quote']

                # print(f"--------------------------------user_message_content: {user_message_content} \n user_message_selected_text: {user_message_selected_text}")

                #for each user_message, make a list od role and content
                user_message_list = []
                for message in last_6_messages:
                    # check if the message contain the field quote
                    if "quote" in message:
                        user_message_list.append({'role': message['role'], 'content': f"selected_text: {message["quote"]} \n query: {message["content"]}"})
                    else:
                        user_message_list.append({'role': message['role'], 'content': f"query: {message["content"]}"})

                # print(f"--------------------------------user_message_list: {user_message_list}")

                # print("Window is idle, creating a new lesson plan...")
                def generate():
                    try:
                        # print(f"--------------------------------selected_text: {selected_text} \n question: {question} \n last_6_messages: {last_6_messages}")
                        stream = start_chat_window(file_path, selected_text, question, last_6_messages, "session_" + session_id + "_window_" + window_id)
                        accumulated_text = ""
                        # fix the stream response, lesson_plan_id should not be present
                        for response_chunk in stream_response(stream):
                            if response_chunk:
                                yield response_chunk
                                # Extract accumulated text from the stream for saving
                                try:
                                    data = json.loads(response_chunk.replace("data: ", "").strip())
                                    if data.get('type') == 'content':
                                        accumulated_text += data.get('text', '')
                                except:
                                    pass
                        
                        # Save the complete response to database
                        if accumulated_text:
                            # print(f"Concept group {lesson_data['concept_name']} explained:\n {accumulated_text}")
                            # db.mess.update_one(
                            #     {'_id': ObjectId(lesson_data['lesson_plan_id'])},
                            #     {'$push': {'concept_group_conversation_history': {'role': 'assistant', 'content': accumulated_text}}}
                            # )

                            db.messages.insert_one({
                                'window_id': window_id,
                                'user_id': request.user['id'],
                                'content': accumulated_text,
                                'role': 'assistant',
                                'created_at': datetime.utcnow()
                            })
                            user_msg = f"selected_text: {selected_text} \n query: {question}"
                            # store_conversation_pair(user_msg, full_output, uid = str(random.randint(1, 1000000)), collection_name = collection_name)
                            store_conversation_pair(user_msg, accumulated_text, uid = str(random.randint(1, 1000000)), collection_name = "session_" + session_id + "_window_" + window_id)
                    except Exception as e:
                        current_app.logger.error(f"Error during streaming: {str(e)}")
                        current_app.logger.error(traceback.format_exc())
                        yield f"data: {json.dumps({'type': 'error', 'message': str(e)})}\n\n"
                return Response(
                    stream_with_context(generate()),
                    mimetype='text/event-stream',
                    headers={
                        'Cache-Control': 'no-cache',
                        'Connection': 'keep-alive',
                        'X-Accel-Buffering': 'no'
                    }
                )

            else:
                current_app.logger.info("deep learning mode is true, creating a new lesson plan for chat window: {window_id}")
                lesson_plan = {
                    'window_id': window_id,
                    'lesson_plan': "", # Contains stringified lesson plan in raw form
                    'selected_text': selected_text,
                    'question': question,
                    'big_picture': {},
                    'concepts_groups': [],
                    'tying_it_all_together': {},
                    'explanation_track': -1,
                    'concept_group_conversation_history': [],
                    # 'user_conversation_history': [],
                    'entire_conversation_history': []
                }
                
                lesson_plan_result = db.lesson_plans.insert_one(lesson_plan)
                lesson_plan_id = lesson_plan_result.inserted_id
                # lesson_plan['_id'] = str(lesson_plan_result.inserted_id)

                db.chat_windows.update_one(
                    {'_id': ObjectId(window_id)},
                    {'$push': {'lesson_plan_ids': lesson_plan['_id']}}
                )

                # 1. Create the lesson plan
                basic_mode = BasicMode()
                concept_list = get_concept_dict(selected_text, question, file_path, file_name)
                concept_list = concept_list.strip().removeprefix("```python").removesuffix("```").strip()
                loaded_data = json.loads(concept_list)
                # 2. Update lesson_plan to the db
                big_picture = loaded_data["orientation"]["big_picture"]
                concepts_groups = loaded_data["concept_groups"]
                tying_it_all_together = loaded_data["tying_it_all_together"]
                lesson_plan['big_picture'] = big_picture
                lesson_plan['concepts_groups'] = concepts_groups
                lesson_plan['tying_it_all_together'] = tying_it_all_together
                lesson_plan['lesson_plan'] = concept_list
                lesson_plan['entire_conversation_history'] = [
                    {
                        "role": "system",
                        "content": f"Initial Context:\nDescription: {big_picture['description']}\nImportance: {big_picture['why']}\nContext: {big_picture['context']}"
                    }
                ]
                db.lesson_plans.update_one(
                    {'_id': ObjectId(lesson_plan_id)},
                    {'$set': lesson_plan}
                )

                # 3. Change state to user confirmation to start
                db.chat_windows.update_one(
                    {'_id': ObjectId(window_id)},
                    {'$set': {'window_state': WindowState.USER_CONFIRMATION_TO_START.value}}
                )
                db.chat_windows.update_one(
                    {'_id': ObjectId(window_id)},
                    {'$set': {'deep_learning_mode': True}}
                )
                print(f"New lesson plan created with id: {lesson_plan['_id']} in window: {window_id}")
                print(f"After sending the lesson plan, the window state is {WindowState.USER_CONFIRMATION_TO_START.value}")
                
                # Stream the lesson plan back to the user
                def generate():
                    try:
                        # Stream the lesson plan data
                        big_picture = loaded_data["orientation"]["big_picture"]
                        concept_groups = loaded_data["concept_groups"]
                        formatted_lesson_plan = "👋 Hey! Let's clear your confusion\n\n"
                        formatted_lesson_plan += "🔍 **What is it about?**\n\n"
                        formatted_lesson_plan += f"{big_picture['description']}\n\n"
                        formatted_lesson_plan += "💡 **Why does it matter?**\n\n"
                        formatted_lesson_plan += f"{big_picture['why']}\n\n"
                        formatted_lesson_plan += "🔍 **Where in the paper?**\n\n"
                        formatted_lesson_plan += f"{big_picture['context']}\n\n"
                        formatted_lesson_plan += "---\n\n"
                        formatted_lesson_plan += f"📚 **Your Learning Roadmap:**\n"
                        formatted_lesson_plan += "---\n\n"
                        # Add concept groups with proper formatting
                        for i, group in enumerate(concept_groups, 1):
                            formatted_lesson_plan += f"{i}. 🎯 **{group['name']}**\n\n"
                            for concept in group['concepts']:
                                formatted_lesson_plan += f"   • {concept['name']}\n\n"
                        formatted_lesson_plan += "---\n\n"
                        formatted_lesson_plan += "**Type yes to continue through each concept group step by step, and feel free to ask questions in between!**\n\n"
                        formatted_lesson_plan += "---"

                        # Add the assistant message to the message collection
                        db.messages.insert_one({
                            'window_id': window_id,
                            'user_id': request.user['id'],
                            'content': formatted_lesson_plan,
                            'role': 'assistant',
                            'created_at': datetime.utcnow()
                        })

                        lesson_plan_json = json.dumps({
                                            'type': 'lesson_plan', 
                                            'data': formatted_lesson_plan
                                        }, ensure_ascii=False)
                        yield f"data: {lesson_plan_json}\n\n"
                        yield f"data: {json.dumps({'type': 'done'})}\n\n"
                        
                    except Exception as e:
                        logging.error(f"Error during streaming lesson plan: {str(e)}")
                        yield f"data: {json.dumps({'type': 'error', 'message': str(e)})}\n\n"

                return Response(
                    stream_with_context(generate()),
                    mimetype='text/event-stream',
                    headers={
                        'Cache-Control': 'no-cache',
                        'Connection': 'keep-alive',
                        'X-Accel-Buffering': 'no'
                    }
                )

        elif window_state == WindowState.USER_CONFIRMATION_TO_START.value:
            # print("Window was in user confirmation state, assuming user always confirms the lesson plan.")
            print("Window was in user confirmation state, getting lesson plan decision...")
            basic_mode = BasicMode()
            lesson_plan_decision = basic_mode.start_lesson_plan_decision(lesson_plan, question)
            print(f"Lesson plan decision: {lesson_plan_decision}")
            if lesson_plan_decision:
                print("User confirmed the lesson plan, moving to ongoing lesson.")
            else:
                # If the user did not confirm the lesson plan, we should go to IDLE state
                halting_lesson_message = "Alright, halting the lesson"
                def generate():
                    # Add the assistant message to the message collection
                    db.messages.insert_one({
                        'window_id': window_id,
                        'user_id': request.user['id'],
                        'content': halting_lesson_message,
                        'role': 'assistant',
                        'created_at': datetime.utcnow()
                    })
                    db.chat_windows.update_one(
                        {'_id': ObjectId(window_id)},
                        {'$set': {'window_state': WindowState.IDLE.value}}
                    )
                    db.chat_windows.update_one(
                        {'_id': ObjectId(window_id)},
                        {'$set': {'deep_learning_mode': False}}
                    )
                    yield f"data: {json.dumps({'type': 'content', 'text': halting_lesson_message})}\n\n"
                    yield f"data: {json.dumps({'type': 'done'})}\n\n"
                return Response(
                    stream_with_context(generate()),
                    mimetype='text/event-stream',
                    headers={
                        'Cache-Control': 'no-cache',
                        'Connection': 'keep-alive',
                        'X-Accel-Buffering': 'no'
                    }
                )
            
            # Assume whatever user sent to be is "YES" to the lesson plan
            # Get the last lesson plan ids associated with the window
            lesson_plan_ids = chat_window['lesson_plan_ids']
            # Extract the last lesson plan id (latest lesson plan id)
            last_lesson_plan_id = lesson_plan_ids[-1]
            lesson_plan = db.lesson_plans.find_one({'_id': ObjectId(last_lesson_plan_id)})

            if not lesson_plan:
                return jsonify({"error": "Lesson plan not found"}), 404

            print(f"Latest lesson plan found with id: {lesson_plan['_id']} in window: {window_id}")

            # Explanation track
            # Move lesson plan to the first concept group
            db.lesson_plans.update_one(
                {'_id': ObjectId(lesson_plan['_id'])},
                {'$set': {'explanation_track': 0}}
            )

            # Get the future and previously covered concepts
            future_concepts = []
            for i, group in enumerate(lesson_plan['concepts_groups']):
                if i > lesson_plan['explanation_track']:
                    future_concepts.extend([concept['name'] for concept in group['concepts']])
            previously_covered_concepts = []
            for i, group in enumerate(lesson_plan['concepts_groups']):
                if i < lesson_plan['explanation_track']:
                    previously_covered_concepts.extend([concept['name'] for concept in group['concepts']])

            print("\n=== Future Concepts ===")
            if future_concepts:
                for i, concept in enumerate(future_concepts, 1):
                    print(f"  • {concept}")
            else:
                print("  No future concepts remaining")
            
            print("\n=== Previously Covered Concepts ===")
            if previously_covered_concepts:
                for i, concept in enumerate(previously_covered_concepts, 1):
                    print(f"  • {concept}")
            else:
                print("  No concepts covered yet")
            print()

            # Update state of the window to ongoing lesson
            db.chat_windows.update_one(
                {'_id': ObjectId(window_id)},
                {'$set': {'window_state': WindowState.ONGOING_LESSON.value}}
            )

            # Capture all necessary data before streaming
            basic_mode = BasicMode()
            lesson_data = {
                'highlighted_text': lesson_plan['selected_text'],
                'big_picture': lesson_plan['big_picture'],
                'concept_name': lesson_plan['concepts_groups'][0]['name'],
                'sub_concepts': lesson_plan['concepts_groups'][0]['concepts'],
                'previously_covered_concepts': previously_covered_concepts,
                'future_concepts': future_concepts,
                'conversation_history': lesson_plan['entire_conversation_history'],
                'lesson_plan_id': lesson_plan['_id']
            }

            def generate():
                try:
                    # Use the improved streaming function
                    text_generator = basic_mode.explain_meta_concept(
                        highlighted_text=lesson_data['highlighted_text'],
                        big_picture=lesson_data['big_picture'],
                        concept_name=lesson_data['concept_name'],
                        sub_concepts=lesson_data['sub_concepts'],
                        previously_covered_concepts=lesson_data['previously_covered_concepts'],
                        future_concepts=lesson_data['future_concepts'],
                        conversation_history=lesson_data['conversation_history']
                    )
                    
                    accumulated_text = ""
                    for response_chunk in stream_response(text_generator, lesson_data['lesson_plan_id']):
                        if response_chunk:
                            yield response_chunk
                            # Extract accumulated text from the stream for saving
                            try:
                                data = json.loads(response_chunk.replace("data: ", "").strip())
                                if data.get('type') == 'content':
                                    accumulated_text += data.get('text', '')
                            except:
                                pass
                    
                    # Save the complete response to database
                    if accumulated_text:
                        print(f"Concept group {lesson_data['concept_name']} explained:\n {accumulated_text}")
                        db.lesson_plans.update_one(
                            {'_id': ObjectId(lesson_data['lesson_plan_id'])},
                            {'$push': {'concept_group_conversation_history': {'role': 'assistant', 'content': accumulated_text}}}
                        )

                        db.messages.insert_one({
                            'window_id': window_id,
                            'user_id': request.user['id'],
                            'content': accumulated_text,
                            'role': 'assistant',
                            'created_at': datetime.utcnow()
                        })
                    
                except Exception as e:
                    logging.error(f"Error during streaming: {str(e)}")
                    yield f"data: {json.dumps({'type': 'error', 'message': str(e)})}\n\n"

            # Start the streaming response
            return Response(
                stream_with_context(generate()),
                mimetype='text/event-stream',
                headers={
                    'Cache-Control': 'no-cache',
                    'Connection': 'keep-alive',
                    'X-Accel-Buffering': 'no'
                }
            )

        elif window_state == WindowState.ONGOING_LESSON.value:
            print("Window was in ongoing lesson state, continuing the lesson.")
            # Get the last lesson plan id
            lesson_plan_ids = chat_window['lesson_plan_ids']
            last_lesson_plan_id = lesson_plan_ids[-1]
            lesson_plan = db.lesson_plans.find_one({'_id': ObjectId(last_lesson_plan_id)})
            
            if not lesson_plan:
                return jsonify({"error": "Lesson plan not found"}), 404

            # Whatever the user responded with, is part of the concept group conversation history.
            updated_conversation_history = lesson_plan['concept_group_conversation_history'] + [{'role': 'user', 'content': question}]
            db.lesson_plans.update_one(
                {'_id': ObjectId(lesson_plan['_id'])},
                {'$set': {'concept_group_conversation_history': updated_conversation_history}}
            )
            
            print(f"Latest lesson plan found with id: {lesson_plan['_id']} in window: {window_id}")
            
            basic_mode = BasicMode()
            
            # Based on the concept group conversation history, decide if we should move to the next concept group or stay in the same concept group
            followup_decision = basic_mode.get_followup_decision(updated_conversation_history)
            print(f"Followup decision: {followup_decision}")
            def generate():
                try:
                    if followup_decision:
                        print("========== Moving to next concept group ==========")
                        lesson_plan = db.lesson_plans.find_one({'_id': ObjectId(last_lesson_plan_id)})
                        
                        # Move concept group history to entire conversation history
                        db.lesson_plans.update_one(
                            {'_id': ObjectId(lesson_plan['_id'])},
                            {'$set': {'entire_conversation_history': lesson_plan['entire_conversation_history'] + lesson_plan['concept_group_conversation_history']}}
                        )
                        
                        # Clear concept group conversation history
                        db.lesson_plans.update_one(
                            {'_id': ObjectId(lesson_plan['_id'])},
                            {'$set': {'concept_group_conversation_history': []}}
                        )
                        
                        # Move to next concept group
                        db.lesson_plans.update_one(
                            {'_id': ObjectId(lesson_plan['_id'])},  
                            {'$set': {'explanation_track': lesson_plan['explanation_track'] + 1}}
                        )
                        
                        # Reload updated lesson plan
                        lesson_plan = db.lesson_plans.find_one({'_id': ObjectId(last_lesson_plan_id)})

                        if lesson_plan['explanation_track'] == len(lesson_plan['concepts_groups']):
                            print("========== User has gone through all the concept groups ==========")
                            # Send tying it all together formatted message
                            def generate_tying_it_all_together_message():
                                try:
                                    tying_it_all_together = lesson_plan['tying_it_all_together']
                                    tying_it_all_together_message = "🎉 **You have finished yout lesson plan, now lets tie it all together**\n\n"
                                    tying_it_all_together_message += f"{tying_it_all_together.get('summary', '')}\n\n"
                                    tying_it_all_together_message += f"**High level connection to the query**\n\n"
                                    tying_it_all_together_message += f"{tying_it_all_together.get('connection', '')}\n\n"
                                    tying_it_all_together_message += f"**What's next?**\n\n"
                                    tying_it_all_together_message += f"{tying_it_all_together.get('what_next', '')}\n\n"
                                    tying_it_all_together_message += "---\n\n"
                                    tying_it_all_together_message += "---"
                                    db.messages.insert_one({
                                        'window_id': window_id,
                                        'user_id': request.user['id'],
                                        'content': tying_it_all_together_message,
                                        'role': 'assistant',
                                        'created_at': datetime.utcnow()
                                    })
                                    tying_it_all_together_json = json.dumps({
                                        'type': 'tying_it_all_together',
                                        'data': tying_it_all_together_message
                                    }, ensure_ascii=False)
                                    yield f"data: {tying_it_all_together_json}\n\n"
                                    yield f"data: {json.dumps({'type': 'done'})}\n\n"
                                except Exception as e:
                                    logging.error(f"Error during streaming tying it all together message: {str(e)}")
                                    yield f"data: {json.dumps({'type': 'error', 'message': str(e)})}\n\n"
                                
                            # If the user has gone through all the concept groups, we should go to IDLE state
                            db.chat_windows.update_one(
                                {'_id': ObjectId(window_id)},
                                {'$set': {'window_state': WindowState.IDLE.value}}
                            )
                            return Response(
                                stream_with_context(generate_tying_it_all_together_message()),
                                mimetype='text/event-stream',
                                headers={
                                    'Cache-Control': 'no-cache',
                                    'Connection': 'keep-alive',
                                    'X-Accel-Buffering': 'no'
                                }
                            )

                        next_concept_group = lesson_plan['concepts_groups'][lesson_plan['explanation_track']]
                        
                        # Calculate concepts
                        future_concepts = []
                        previously_covered_concepts = []
                        for i, group in enumerate(lesson_plan['concepts_groups']):
                            if i > lesson_plan['explanation_track']:
                                future_concepts.extend([concept['name'] for concept in group['concepts']])
                            elif i < lesson_plan['explanation_track']:
                                previously_covered_concepts.extend([concept['name'] for concept in group['concepts']])
                        
                        # Use improved streaming for next concept group
                        text_generator = basic_mode.explain_meta_concept(
                            highlighted_text=lesson_plan['selected_text'],
                            big_picture=lesson_plan['big_picture'],
                            concept_name=next_concept_group['name'],
                            sub_concepts=next_concept_group['concepts'],
                            previously_covered_concepts=previously_covered_concepts,
                            future_concepts=future_concepts,
                            conversation_history=lesson_plan['entire_conversation_history']
                        )
                        
                        accumulated_text = ""
                        for response_chunk in stream_response(text_generator, lesson_plan['_id']):
                            if response_chunk:
                                yield response_chunk
                                # Extract accumulated text for saving
                                try:
                                    data = json.loads(response_chunk.replace("data: ", "").strip())
                                    if data.get('type') == 'content':
                                        accumulated_text += data.get('text', '')
                                except:
                                    pass
                        
                        # Save response to database
                        if accumulated_text:
                            print(f"Concept group {next_concept_group['name']} explained:\n {accumulated_text}")
                            db.lesson_plans.update_one(
                                {'_id': ObjectId(lesson_plan['_id'])},
                                {'$push': {'concept_group_conversation_history': {'role': 'assistant', 'content': accumulated_text}}}
                            )
                            db.messages.insert_one({
                                'window_id': window_id,
                                'user_id': request.user['id'],
                                'content': accumulated_text,
                                'role': 'assistant',
                                'created_at': datetime.utcnow()
                            })
                            
                            
                    else:
                        print("========== Staying in the same concept group ==========")
                        lesson_plan = db.lesson_plans.find_one({'_id': ObjectId(last_lesson_plan_id)})
                        
                        # Use improved streaming for explanation response
                        text_generator = basic_mode.get_explanation_response(
                            question=question,
                            conversation_history=updated_conversation_history
                        )
                        
                        accumulated_text = ""
                        for response_chunk in stream_response(text_generator):
                            if response_chunk:
                                yield response_chunk
                                # Extract accumulated text for saving
                                try:
                                    data = json.loads(response_chunk.replace("data: ", "").strip())
                                    if data.get('type') == 'content':
                                        accumulated_text += data.get('text', '')
                                except:
                                    pass
                        
                        # Save response to database
                        if accumulated_text:
                            print(f"Concept group {lesson_plan['concepts_groups'][lesson_plan['explanation_track']]['name']} response:\n {accumulated_text}")
                            db.lesson_plans.update_one(
                                {'_id': ObjectId(lesson_plan['_id'])},
                                {'$push': {'concept_group_conversation_history': {'role': 'assistant', 'content': accumulated_text}}}
                            )
                            db.messages.insert_one({
                                'window_id': window_id,
                                'user_id': request.user['id'],
                                'content': accumulated_text,
                                'role': 'assistant',
                                'created_at': datetime.utcnow()
                            })

                except Exception as e:
                    logging.error(f"Error during streaming: {str(e)}")
                    yield f"data: {json.dumps({'type': 'error', 'message': str(e)})}\n\n"

            return Response(
                stream_with_context(generate()),
                mimetype='text/event-stream',
                headers={
                    'Cache-Control': 'no-cache',
                    'Connection': 'keep-alive',
                    'X-Accel-Buffering': 'no'
                }
            )
        
    except Exception as e:
        logging.error(f"Error sending message: {str(e)}")
        current_app.logger.error(traceback.format_exc())
        return jsonify({"error": str(e)}), 400
    

@chat_bp.route('/dummy-stream', methods=['POST'])
@login_required
def dummy_stream():
    """
    Dummy streaming endpoint that takes message and selected_text and returns a streamed dummy response
    """
    try:
        data = request.json
        message = data.get('message', '')
        selected_text = data.get('selected_text', '')
        
        current_app.logger.info(f"Dummy stream request - message: {message}, selected_text: {selected_text}")
        
        if not message:
            return jsonify({"error": "Message is required"}), 400
        
        def generate():
            try:
                # Use the dummy_stream_response function and wrap it with stream_response for proper formatting
                text_generator = dummy_stream_response(message, selected_text)
                
                accumulated_text = ""
                for response_chunk in stream_response(text_generator):
                    if response_chunk:
                        yield response_chunk
                        # Extract accumulated text from the stream (optional, for logging)
                        try:
                            data = json.loads(response_chunk.replace("data: ", "").strip())
                            if data.get('type') == 'content':
                                accumulated_text += data.get('text', '')
                        except:
                            pass
                
                current_app.logger.info(f"Dummy stream completed. Total text: {len(accumulated_text)} characters")
                
            except Exception as e:
                current_app.logger.error(f"Error during dummy streaming: {str(e)}")
                current_app.logger.error(traceback.format_exc())
                yield f"data: {json.dumps({'type': 'error', 'message': str(e)})}\n\n"
        
        return Response(
            stream_with_context(generate()),
            mimetype='text/event-stream',
            headers={
                'Cache-Control': 'no-cache',
                'Connection': 'keep-alive',
                'X-Accel-Buffering': 'no'
            }
        )
        
    except Exception as e:
        current_app.logger.error(f"Error in dummy stream endpoint: {str(e)}")
        current_app.logger.error(traceback.format_exc())
        return jsonify({"error": str(e)}), 400
    

