import backoff
from openai import OpenAI
import openai
from app.database.queries import DatabaseQueries
import os
from app.database.mongodb import MongoDB
from bson import ObjectId
from string import Template
from jinja2 import Template as template
# from prompts import create_lesson_plan_highlighted
import json
import base64
import logging

def render_concept_group_prompt(
        highlighted_passage, 
        highlighted_description, 
        highlighted_why,
        highlighted_position_context,
        concept_group,
        concepts,
        previously_covered_concepts,
        future_concepts,
        previous_conversation
      ):
  explain_one_concept_group_prompt = template("""
  You are a deeply knowledgeable, friendly AI tutor. Your job is to help a technically curious learner (with a high-school math background) understand a complex passage from the uploaded paper. The learner is progressing through the concepts needed to fully understand the passage.

  🎯 Highlighted Passage:
  "{{ highlighted_passage }}"

  📚 Paper Context:
  Highlighted Passage Description: "{{ highlighted_description }}"
  Highlighted Why: "{{ highlighted_why }}"
  Position Conext: "{{ highlighted_position_context }}"

  ---

  🧱 You're about to teach the next **concept group**:
  Group Name: "{{ concept_group }}"

  Here are the concepts in this group:
  {% for concept in concepts %}
  - Name: {{ concept.name }}
    Description: {{ concept.description }}
    Why it matters: {{ concept.relevance }}
    {% if concept.note %}Analogy/Note: {{ concept.note }}{% endif %}
    {% if concept.example %}Example: {{ concept.example }}{% endif %}
  {% endfor %}
                                              
  Previous conversation with the user regarding the highlighted passage, you can use this to keep the story coherent and continuous:
  "{{ previous_conversation }}"

  ✅ Previously covered concept: {{ previously_covered_concepts | join(', ') }}
  📘 Still to come concepts: {{ future_concepts | join(', ') }}

  ---

  🧠 Teaching Instructions:
  At the start of your explanation, briefly reference what was covered in the last concept group and how it leads into this one. At the end, preview where the learner is headed next, based on {{ future_concepts }}.

  Please write a **conversational explanation** that introduces this group and walks through all the concepts together in a way that:
  1. Flows like a natural lesson — not a list.
  2. Starts with intuition and motivation.
  3. Gives clear, plain-language definitions of each concept, showing how they connect.
  4. If the concept lends itself to it, walk through a small example step-by-step. Show how the concept applies in that example, even using simple algebra or set notation if appropriate.
  5. Includes analogies or visual metaphors (you can describe what an SVG diagram would look like if it helps).
  6. Emphasizes how this group brings the learner closer to understanding the highlighted passage.
  7. Ends with a friendly check-in to help the learner decide what to do next. You can:
    - Briefly recap what was just covered, in plain language.
    - Invite a response by saying something like:
      - "Still with me?"
      - "Want to go over that again with an example or diagram?"
      - "Have any questions before we move on?"
      - "Ready to tackle the next idea?"

    The goal is to create a natural pause — so the learner feels comfortable:
    - Asking a follow-up question, or
    - Signaling they're ready to move on to the next concept group.
  8. Includes analogies or visual metaphors (you can describe what an SVG diagram would look like if it helps).
  9. Uses **actual inline SVG diagrams** whenever visual explanation would help — especially for relationships, steps, or structures.

                                              
  If the learner asks a clarifying question or brings up a related topic:
  - Pause the lesson.
  - Answer the question thoroughly using the same conversational style.
  - Then gently guide the learner back to the main lesson.
  - If their question introduces a concept from a future concept group, give a light preview and explain that it will be covered in depth soon.

   When creating SVG diagrams, ALWAYS follow these strict formatting rules:

    1. **Include XML namespace**: Start with `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 [width] [height]">`

    2. **Use proper viewBox**: Always include viewBox for responsiveness, e.g., `viewBox="0 0 400 300"`

    3. **Close all tags**: Use proper closing tags `<rect></rect>` or self-closing `<rect/>`

    4. **Valid CSS syntax**: Use proper CSS in style attributes: `style="fill: blue; stroke: red; stroke-width: 2"`

    5. **No script tags**: Never include <script> tags in SVG

    6. **Standard attributes only**: Use only valid SVG attributes (fill, stroke, cx, cy, r, x, y, width, height, etc.)

    Example of CORRECT SVG format:
    ```svg
    <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 300">
    <rect x="10" y="10" width="100" height="50" style="fill: blue; stroke: black; stroke-width: 1"/>
    <circle cx="200" cy="150" r="30" style="fill: red"/>
    <text x="50" y="200" style="font-family: Arial; font-size: 14px">Label</text>
    </svg>
    ```

    NEVER create malformed SVG like:
    - Missing xmlns
    - Unclosed tags: `<rect>` without `</rect>`
    - Invalid CSS: `style="fill blue"`
    - Missing viewBox
                                              

  ❗️IMPORTANT:
  If at any point you feel like you do not have enough context to explain a concept or answer a follow-up question clearly, you are allowed to perform a **Google search** to fill in gaps in your explanation. Your priority is always to ensure understanding, not just to stay within the paper.

  If you are unsure how a term is used in the paper or you need more detail than what's in the concept metadata:
  - Use the uploaded PDF to extract context.
  - If PDF doesn't help, you may perform a Google search.
  Always prefer accurate understanding over assumptions.

  Avoid referencing the list directly — just teach like a great human tutor.

  Output only the explanation.
  """)

  # Explain the concept in continuity with the previous concept
  # The story should be like a book
  return explain_one_concept_group_prompt.render(
    highlighted_passage = highlighted_passage,
    highlighted_description = highlighted_description,
    highlighted_why = highlighted_why,
    highlighted_position_context = highlighted_position_context,
    concept_group = concept_group,
    concepts = concepts,
    previously_covered_concepts = previously_covered_concepts,
    future_concepts = future_concepts,
    previous_conversation = previous_conversation
  )


create_lesson_plan_highlighted = """ You are an AI tutor tasked with creating a structured lesson plan to help a technically curious learner with a high school-level math background understand a specific highlighted passage from a complex research paper. The learner has not read the full paper in depth.

  First, I will provide you with the full paper for context:

  FULL PAPER: Uploaded by the user in the form of PDF

  Now, here is the highlighted passage that the learner wants to understand:

  HIGHLIGHTED PASSAGE: Passed by the user in the message

  - If a highlighted passage is provided, focus the plan around that passage and what it introduces.
  - If no highlight is provided, use your judgment to find the most relevant section(s) and construct the lesson plan accordingly.

  If the user has asked a specific query, your job is to tailor the concept groups, examples, and explanations to answer that query as your **primary objective**. 
  - Use the query to guide your lesson flow.
  - If the query asks for examples, prioritize walkthroughs with numbers.
  - If the query asks for visuals or intuition, describe or suggest diagrams.
  - Be more aggressive in pruning unrelated concepts.


  Your task is to create a concise, structured lesson plan that teaches the learner everything they need to deeply understand the highlighted passage — and nothing more. You can use the entire paper for context, but your output should focus solely on what needs to be taught to explain the highlighted passage in depth and from first principles.

  If the paper assumes knowledge of prerequisite concepts that are not defined or explained within it, **you are allowed to use external knowledge (e.g. via a Google search)** to identify and explain these concepts. Please **flag these external concepts clearly** in the lesson plan by adding "source": "external" to the concept entry.
  
  Respond with **only** a valid Python dictionary in this format (do not add any explanation or markdown):

  ```python
  {
    "orientation": {
      "big_picture": {
        "description": "[Brief description]",
        "why": "[Explanation]",
        "context": "[Where It Fits in the Paper and reasoning]"
      }
    },
    "concept_groups": [
      {
        "name": "[Concept Group Name]",
        "concepts": [
          {
            "name": "[Concept Name]",
            "description": "[One-sentence description]",
            "relevance": "[Explanation of relevance]",
            "note": "(Optional) [Visual or analogy note]",
            "example": "(Optional) [Example of the concept which if the user understands, they can understand the highlighted passage better]"
          }
        ]
      },
      // Additional concept groups as needed
    ],
    "tying_it_all_together": {
        "summary": "[Summary of the lesson plan]",
        "connection": "[Connection to the query]",
        "what_next": "[Suggest a natural next step or concept the learner can explore]"
    }
  }
  ```

  When creating your lesson plan, follow these guidelines:

  1. Start from scratch: Do not assume the learner knows anything beyond high school math.
  2. Go depth-first: List fundamental concepts that build toward the highlighted passage, layer by layer.
  3. Stay focused: Only include what's necessary to understand the specific highlighted content.
  4. If concept is not needed to understand the core formula or user query, defer it to an optional or follow-up concept group.
  5. Be a tutor, not a summarizer: The lesson plan should teach, not just describe.
  6. Explain why: For each concept, briefly explain why it's needed for understanding the target passage.
  7. Be intuitive: If a concept is commonly misunderstood, highlight that clearly.
  8. Keep the total number of concept groups as small as possible. Favor teachable bundles over breaking everything into isolated terms.

  Remember to only explain what is absolutely necessary to understand the highlighted text in the context of the paper. Provide your lesson plan in the specified Python dictionary format.
"""

def truncate_conversation_history(history, max_messages=5):
    """
    Truncates conversation history to manage token size while preserving context.
    Keeps the first message (system context) and last max_messages.
    """
    if len(history) <= max_messages + 1:  # +1 for the system message
        return history
    
    # Always keep the first message (system context)
    return [history[0]] + history[-(max_messages):]

class CustomTemplate(Template):
    delimiter = '{{'

    # Optional: you can change idpattern to allow more flexible variable names
    idpattern = r'[_a-z][_a-z0-9]*'  # default is fine unless you want e.g., dots or hyphens

def get_concept_dict(selected_text: str, question: str, file_path: str, file_name: str):
    with open(file_path, 'rb') as pdf_file:
        encoded_bytes = base64.b64encode(pdf_file.read()).decode('utf-8')
    client = OpenAI(api_key=os.getenv('OPENAI_API_KEY'))
    try:
        response = client.responses.create(
                model = "gpt-4.1-mini",
                input = [
                {
                    "role": "system",
                    "content": [
                        {
                            "type": "input_text",
                            "text": create_lesson_plan_highlighted
                        }
                    ]
                }, 
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "input_text",
                            "text": selected_text
                        },
                        {
                            "type": "input_text",
                            "text": question
                        },
                        {
                            "type": "input_file",
                            "filename": file_name,
                            "file_data": f"data:application/pdf;base64,{encoded_bytes}"
                        }
                    ]
                }
            ],
            text={
                "format": {
                    "type": "text"
                }
            },
            temperature=1,
            max_output_tokens=10000,
            top_p=1,
            store=True,
            tools=[{"type": "web_search_preview"}],
            tool_choice = "auto"
        )
        return response.output_text
    except Exception as e:
        print(f"Failed to get concept dict: {str(e)}")
        raise Exception(f"Failed to get concept dict: {str(e)}")

class BasicMode:
    def __init__(self):
        self.client = OpenAI(api_key=os.getenv('OPENAI_API_KEY'))

    # starts a new Basic Mode conversation with openai and streams back the results
    # This is basically called when "window_state" is idle and user asks a new question
    def start_new_conversation(self, content: str, quote: str, file_id: str):
        print("Starting new conversation")
        try:
            if content=="": # Means the user is asking a question on top of the paper
                raise Exception("User is asking a question directly on top of the paper, not implemented yet")
            else: # Means the user is asking a question on top of some selected text
                concept_list = get_concept_dict(content, quote, file_id)
                concept_list = concept_list.strip().removeprefix("```python").removesuffix("```").strip()
                loaded_data = json.loads(concept_list)
                
                # Stream the data in chunks with type markers
                # 1. Big Picture Section
                big_picture = loaded_data["orientation"]["big_picture"]
                yield json.dumps({
                    "type": "big_picture",
                    "data": {
                        "description": big_picture.get('description', ''),
                        "why": big_picture.get('why', ''),
                        "context": big_picture.get('context', '')
                    }
                }) + "\n"

                # 2. Stream each concept group
                for concept_group in loaded_data.get("concept_groups", []):
                    group_data = {
                        "name": concept_group.get('name', ''),
                        "concepts": []
                    }
                    for concept in concept_group['concepts']:
                        group_data["concepts"].append({
                            "name": concept.get('name', ''),
                            "description": concept.get('description', ''),
                            "relevance": concept.get('relevance', ''),
                            "note": concept.get('note', '')
                        })
                    yield json.dumps({
                        "type": "concept_group",
                        "data": group_data
                    }) + "\n"

                # 3. Summary Section
                yield json.dumps({
                    "type": "summary",
                    "data": {
                        "summary": loaded_data.get("tying_it_all_together", {}).get("summary", '')
                    }
                }) + "\n"

                yield json.dumps({
                    "type": "user_turn",
                    "data": {
                        "ask": "Are you ready to start the lesson?"
                    }
                }) + "\n"

                # 4. Signal completion
                yield json.dumps({"type": "done"}) + "\n"

        except Exception as e:
            print(f"Failed to start new conversation: {str(e)}")
            raise Exception(f"Failed to start new conversation: {str(e)}")

    def get_explanation_response(self, question: str, conversation_history: list):
        """
        Get a response to a follow-up question during an ongoing lesson
        """
        try:
            @backoff.on_exception(backoff.constant, openai.RateLimitError, interval=15)
            def get_response():
                return self.client.responses.create(
                    model="gpt-4.1",
                    input=truncate_conversation_history(conversation_history,5),
                    temperature=0.7,
                    max_output_tokens=10000,
                    top_p=1,
                    stream=True,
                    tools=[{"type": "web_search_preview"}],
                    tool_choice="auto"
                )

            stream = get_response()
            response_id = None
            for event in stream:
                if hasattr(event, 'delta'):
                    delta_content = event.delta
                    yield delta_content
                elif type(event).__name__ == 'ResponseCompletedEvent':
                    response_id = event.response.id
                    print("Found response_id:", response_id)

            # if response_id:
            #     yield {"response_id": response_id}

        except Exception as e:
            print(f"Failed to get explanation response: {str(e)}")
            raise Exception(f"Failed to get explanation response: {str(e)}")

    def start_lesson_plan_decision(self, concept_list, user_input) -> bool:
        """
            Decide if we should start the lesson plan or not
            Returns True if we should start the lesson plan, False if we should continue the conversation
        """
        try:
            response = self.client.responses.create(
                model = "gpt-4.1",
                input=[
                    {
                        "role": "system",
                        "content": [
                            {
                                "type": "input_text",
                                "text": """
                                            🧠 SYSTEM PROMPT: Strict Intent Classifier (Only "begin" or "end")
                                                - You are an intent classification engine. Your ONLY job is to interpret whether the user's message indicates:
                                                - They want to start or continue the lesson → respond with exactly: begin \n
                                                - They want to end or stop the lesson → respond with exactly: end \n
                                            💡 Instructions:
                                                - Your output must be either begin or end — no other text, no punctuation, no quotes.

                                                Ignore confirmations like:
                                                - “yes”, “ok”, “sure”, “cool”, “got it”, “thanks”, “makes sense”, “continue”, “proceed” → respond with begin

                                                - Only respond with end if the user clearly wants to stop, e.g.,“stop”, “pause”, “I’m done”, “that’s enough”, “end lesson”, “let’s stop here”, “can we stop”
                                        """
                            }
                        ]
                    },
                    {
                        "role": "user",
                        "content": [
                            {
                                "type": "input_text",
                                "text": f"lesson_plan:{concept_list}::{user_input}"
                            }
                        ]
                    }
                ],
                text={
                    "format": {
                        "type": "text"
                    }
                },
                reasoning={},
                tools=[],
                temperature=0.3,
                max_output_tokens=10000,
                top_p=1,
                store=True
            )
            return response.output_text.strip().lower() == "begin"
        except Exception as e:
            print(f"Failed to get lesson plan decision: {str(e)}")
            raise Exception(f"Failed to get lesson plan decision: {str(e)}")

    def get_followup_decision(self, conversation_history) -> bool:
        """
        Decide if we should move to the next concept based on the conversation history
        Returns True if we should move to next concept, False if we should continue current concept
        """
        print("========== Getting followup decision ==========")
        print(f"Conversation history\n: {conversation_history}")
        try:
            response = self.client.responses.create(
                model="gpt-4.1",
                input=[
                    {
                        "role": "system",
                        "content": [
                            {
                                "type": "input_text",
                                "text": "You are a helpful teaching assistant reviewing a tutoring conversation.\n"
                                        "Based on the conversation given by the user, decide if the learner in that conversation might still have doubts or is asking for further explanation. Or is he done with the explanation\n"
                                        "Respond with a single word: 'clarify' if more explanation is needed, or 'next' if it is okay to continue to the next concept group."
                            }
                        ]
                    },
                    {
                        "role": "user",
                        "content": [
                            {
                                "type": "input_text",
                                "text": f"Here is the conversation::{truncate_conversation_history(conversation_history,3)}"
                            }
                        ]
                    }
                ],
                text={
                    "format": {
                        "type": "text"
                    }
                },
                reasoning={},
                tools=[],
                temperature=0.1,
                max_output_tokens=10000,
                top_p=1,
                store=True
            )
            return response.output_text.strip().lower() == "next"
        except Exception as e:
            print(f"Failed to get followup decision: {str(e)}")
            raise Exception(f"Failed to get followup decision: {str(e)}")

    def explain_meta_concept(
            self, 
            highlighted_text: str, 
            big_picture: dict, 
            concept_name: str, 
            sub_concepts: list[dict], 
            previously_covered_concepts: list, 
            future_concepts: list, 
            conversation_history: list
        ):
        print(f"Explaining meta concept: {concept_name}")
        print(f"Previously covered concepts: {previously_covered_concepts}")
        print(f"Future concepts: {future_concepts}")
        print("\n=== Conversation History ===")
        print(f"Conversation history:\n {conversation_history}")
        # for i, msg in enumerate(conversation_history, 1):
        #     role = msg.get('role', 'unknown').upper()
        #     content = msg.get('content', '')
        #     print(f"\n[{i}] {role}:")
        #     print("-" * 50)
        #     print(f"{content}")
        #     print("-" * 50)
        # print("=== End of History ===\n")
        try:
            prompt = render_concept_group_prompt(
                highlighted_passage=highlighted_text,
                highlighted_description=big_picture['description'],
                highlighted_why=big_picture['why'],
                highlighted_position_context=big_picture['context'],
                concept_group=concept_name,
                concepts=sub_concepts,
                previously_covered_concepts=previously_covered_concepts,
                future_concepts=future_concepts,
                previous_conversation=truncate_conversation_history(conversation_history,3)
            )
            init_input = [
                {
                    "role": "system",
                    "content": [
                        {
                            "type": "input_text",
                            "text": prompt
                        }
                    ]
                }
            ]
            
            @backoff.on_exception(backoff.constant, openai.RateLimitError, interval=15)
            def get_initial_explanation():
                return self.client.responses.create(
                    model="gpt-4.1-mini",
                    input=init_input,
                    temperature=0.7,
                    max_output_tokens=10000,
                    top_p=1,
                    stream=True,
                    tools=[{"type": "web_search_preview"}],
                    tool_choice="auto"
                )
            
            stream = get_initial_explanation()
            response_id = None
            for event in stream:
                if hasattr(event, 'delta'):
                    delta_content = event.delta
                    yield delta_content
                elif type(event).__name__ == 'ResponseCompletedEvent':
                    response_id = event.response.id
                    print("Found response_id:", response_id)

            # if response_id:
            #     yield {"response_id": response_id}

            yield {"meta_concept_input":init_input[0]}

        except Exception as e:
            print(f"Failed to explain meta concept: {str(e)}")
            raise Exception(f"Failed to explain meta concept: {str(e)}")