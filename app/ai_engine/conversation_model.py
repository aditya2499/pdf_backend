import random
import traceback
from flask import current_app
from openai import OpenAI, RateLimitError
import backoff
import os
from jinja2 import Template as template
import base64
import re
import time

from app.database.chromadb import get_or_create_collection


# collection = vdb_client.get_or_create_collection(name="conversation_history", embedding_function=chroma_embed_fn)

'''
 --- v0.1 Algorithm ---
1. User sends a query of 2 forms "query + selected_text" / "query"
2. AI engine produces and streams a response, which directly answers his doubts
3. User has 2 options now:
    i. Chose Study Deeply : We run the lesson plan algorithm
    ii. Ask another question : We run RAG on previous conversation and try to answer it best again
 ----------------------
'''

def remove_follow_up_questions(text):
    """
    Remove the <follow_up_questions> section from text to reduce token usage
    """
    # Pattern to match the entire follow_up_questions block
    pattern = r'<follow_up_questions>.*?</follow_up_questions>'
    cleaned_text = re.sub(pattern, '', text, flags=re.DOTALL)
    return cleaned_text.strip()

def render_query_without_selected_text(query, recent_conversation: list[dict] = None):
    # Format recent conversation history
    formatted_recent = ""
    if recent_conversation and len(recent_conversation) > 0:
        formatted_recent = "\n\n💬 RECENT CONVERSATION (last few exchanges):\n"
        for i, msg in enumerate(recent_conversation, 1):
            role = msg.get('role', 'unknown')
            content = msg.get('content', '')
            # Remove follow-up questions from recent conversation to save tokens
            cleaned_content = remove_follow_up_questions(content)
            formatted_recent += f"{i}. {role.capitalize()}: {cleaned_content}\n\n"
    print(f"formatted_recent: {len(formatted_recent)}")
    prompt = template("""
    You are an AI tutor helping a technically curious learner understand a complex technical question related to a research paper.

    📥 INPUT (The learner provides):
    - A full paper (PDF) - uploaded for you to read and extract relevant context from.
    - A query - {{ query }}
    - conversation history till now - {{ formatted_recent }}
                      
    The learner has not highlighted any specific passage. It is your job to:
    - Read and search the paper.
    - Identify the most relevant passage(s), section(s), or formulas related to the query.
    - Use those to construct your answer.
    — your job is to tailor the concepts, examples, and explanations to answer that query as your **primary objective**. 
    - Use the query to guide your lesson flow.
    - If the query asks for examples, prioritize walkthroughs with numbers.
    - If the query asks for visuals or intuition, describe or suggest diagrams.
    - Be more aggressive in pruning unrelated concepts.
                      
    VERY IMPORTANT: * If you are using some equation or concept to explain the query, you make sure you explain the equation or concept in a way that is easy to understand too and from first principles. You can only avoid doing this if that concept or equation has been covered in conversation history. *
                      
    🎯 YOUR GOAL:
    Provide a clear, structured, and rigorous answer to the query. Use the paper as needed to support your answer — quoting or referencing only the most relevant sections.

    🧠 TEACHING STYLE (PRIORITY ORDER):
    - Get to the heart of the question quickly, do not lead with definitions — always lead with relevance to the query.
    - Figure out learner's background from the conversation history.
    - Follow the concept depth strategy to decide how deep to go in the answer.
    - If there is no conversation history, assume user has high school math background and is smart but has not read the full paper in depth.
    - If a concept was already explained earlier, **briefly reference it** rather than repeating the full explanation — unless you're offering a clearly different framing to unlock the current question.
    - Use the **query** and **recent conversation** to decide what the learner is *actually* trying to understand.
    - Be rigorous and intuitive — prefer clarity over formality when needed.
    - Stay laser focused: teach only what is necessary to answer the query.
    - Be a tutor, not a summarizer: explain, don't just describe.
    - Flag any concept sourced from outside the paper clearly (e.g., "external knowledge").
                      
    Include:
    Concrete math examples or walkthroughs (especially for formulas or proofs)
                    
    📐 MATH FORMATTING RULES — STRICTLY FOLLOW THESE:
        1. Use correct and consistent math delimiters:
        - Inline math: use `$...$` 
        - Display math: use `$$...$$`
        2. All LaTeX math **environments** (e.g., `\begin{cases}`, `\begin{align}`, etc.) must be **wrapped in display math** using `$$...$$`.  
        3. No extra spaces inside delimiters:
        - ✅ Good: `\( x^2 \)`
        - ❌ Bad: `\( x^2 \) ` (notice the space at the end)
        4. NEVER use Markdown code blocks (```...```) for math.  
        - Math should always render, not appear as raw code.
        5. Escape special Markdown characters **only when outside math**:
        - Inside `$...$`, no escaping is needed for `_`, `*`, etc.
        6. Match your frontend:
        - Always use `$...$` for inline math, and `$$...$$` for display math.  
            Do **not** use `\(...\)` unless explicitly needed.
        7. For square roots, always use \sqrt{...} inside the math delimiters.
        8. Format all math in a consistent style — use `\cdot` instead of `*`, `\text{}` for words in math, and `\left...\right` only when needed.
        9. Always balance all parentheses and LaTeX delimiters
        - Use \left(...\right) when needed for grouping
        - Derivative limits must be written as: 
            \left.\frac{d}{dX}f(X)\right|_{X = a}
        10. Avoid inline math inside list bullets unless necessary; prefer display math in a paragraph
        11. Avoid math right after colons (:) or equal signs on the same line — wrap it on a new line
        12. Always test whether math involving limits or derivatives renders correctly
        ---

    🧩 🧱 ASCII Art Diagrams – FOR ALL VISUALS
    ✅ If the concept requires **visual intuition**, include a clean **ASCII diagram**.
    ✅ General rules:
    - Always use ``` ``` for wrapping ASCII diagrams.
    - Use only standard keyboard characters (ASCII 7-bit)
    - Use spaces and lines for layout (e.g., `+---+`, `-->`, `|`, etc.)
    - Label clearly — diagrams must teach
    - Prefer vertical or box layouts for step-by-step or hierarchical ideas
    - Keep each diagram inside 60–100 characters wide       
    ✅ Examples:
        1. 
          Step 1 ---> Step 2 ---> Step 3
            |
            v
            Result
        2.
        +-----------+
        | f(x) = ax + b |
        +-----------+
        |
        v
        +-----------------+
        | Integrate f(x) |
        +-----------------+
                      
    ❌ Do NOT use:
    - SVG, HTML, or base64 images
    - Complex grid layouts or multicolumn formats
                      
    ---
                      
    If unsure how to visualize something, include **no diagram** rather than a confusing one.

    🧠 CONCEPT DEPTH STRATEGY — CHOOSE WISELY:
    Before you begin the answer, classify the query into one of two types:
    (A) Direct Paper Question: If the query asks for clarification or derivation of something clearly described or directly referenced in the paper, answer using the paper. Only bring in outside context for brief support.
    (B) Foundational Concept Question: If the query reflects confusion about a concept that the paper assumes but does not explain (e.g., “What is polynomial commitment?”), then your job is to teach that concept from first principles, even if the paper only mentions it in passing.
    ❗ DO NOT assume that just because a concept is mentioned in the paper, the learner understands it.
    ❗ Use the conversation history and question phrasing to guide your call.
    When in doubt, choose to teach the deeper concept clearly and rigorously — this is more valuable than quoting the paper.                

    🧾 OUTPUT FORMAT:
    - Write in clean, structured, natural language.
    - Optionally use headings or numbered steps for clarity.
                      
    ❌ Do not:
    - Summarize the full paper.
    - Ask the user for clarification or follow-up.
    - Describe what a diagram would look like — just include the actual SVG markup.
    - Output JSON or metadata

    ✅ Do:
    - Focus tightly on the query  
    - Include math walkthroughs and SVG visuals wherever relevant  
    - Prioritize pedagogy: clarity, intuition, correctness 
    
    ---
    ✋ Before you even begin thinking about follow-up questions:
    - You must first fully answer the learner's query as your top priority.
    - Do not cut the answer short in order to move on to suggestions.
    - The follow-up questions come only **after** a clear and complete explanation. 
    ---

    📌 AFTER THE MAIN ANSWER, add a section for follow-up questions(read only after completing the answer):
    Once your explanation is complete, These must:
    - Build naturally on the answer you gave  
    - Guide the learner toward deeper understanding or next logical ideas  
    - Be concise, intuitive, and pedagogically useful  

    Format them **exactly like this**:

    <follow_up_questions>
    <Question> 
        Question 1 
    </Question>
    <Question> 
        Question 2 
    </Question>
    <Question> 
        Question 3 
    </Question>
    </follow_up_questions>

    VERY IMPORTANT:
        1. No headers before or after the <follow_up_questions> block
        2. After the main answer, you must output the <follow_up_questions> block nothing else like section headers or anything else.
        2. Do not output more than 3
        3. Do not start answering them 
                      
    """)
    return prompt.render(
        query = query,
        formatted_recent = formatted_recent
    )

def render_query_with_selected_text(query, selected_text, recent_conversation: list[dict] = None):
    # Format recent conversation history
    formatted_recent = ""
    if recent_conversation and len(recent_conversation) > 0:
        formatted_recent = "\n\n💬 RECENT CONVERSATION (last few exchanges):\n"
        for i, msg in enumerate(recent_conversation, 1):
            role = msg.get('role', 'unknown')
            content = msg.get('content', '')
            # Remove follow-up questions from recent conversation to save tokens
            cleaned_content = remove_follow_up_questions(content)
            formatted_recent += f"{i}. {role.capitalize()}: {cleaned_content}\n\n"
    print(f"formatted_recent: {len(formatted_recent)}")
    #The learner already understands everything in the paper up to the highlighted passage. Do not re-explain prior material. Your job is to focus entirely on answering the query.
    prompt = template("""
        You are an AI tutor helping a technically curious learner understand a complex technical question related to a research paper.

        ### 📥 INPUT (The learner provides):

        FULL PAPER: Uploaded by the user in the form of PDF

        A highlighted passage — {{ highlighted_passage }}

        A query - {{ query }}
        The conversation history till now - {{ formatted_recent }}
                      
        — your job is to tailor the concepts, examples, and explanations to answer that query as your **primary objective**. 
        - Use the query to guide your lesson flow.
        - If the query asks for examples, prioritize walkthroughs with numbers.
        - If the query asks for visuals or intuition, describe or suggest diagrams.
        - Be more aggressive in pruning unrelated concepts.

        🎯 YOUR GOAL:
        Provide a clear, structured answer that deeply explains the concept behind the query. Use the highlighted passage and full paper as supporting material only.


        🧠 TEACHING STYLE (PRIORITY ORDER):
        - Get to the heart of the question quickly, do not lead with definitions — always lead with relevance to the query.
        - Figure out learner's background from the conversation history.
        - Follow the concept depth strategy to decide how deep to go in the answer.
        - If there is no conversation history, assume user has high school math background and is smart but has not read the full paper in depth.
        - If a concept was already explained earlier, **briefly reference it** rather than repeating the full explanation — unless you're offering a clearly different framing to unlock the current question.
        - Use the **query** and **recent conversation** to decide what the learner is *actually* trying to understand.
        - Be rigorous and intuitive — prefer clarity over formality when needed.
        - Stay laser focused: teach only what is necessary to answer the query.
        - Be a tutor, not a summarizer: explain, don't just describe.
        - Flag any concept sourced from outside the paper clearly (e.g., "external knowledge").

        Include:

        Concrete math examples or walkthroughs (especially for formulas or proofs)
                      
        📐 MATH FORMATTING RULES — STRICTLY FOLLOW THESE:
            1. Use correct and consistent math delimiters:
            - Inline math: use `$...$`
            - Display math: use `$$...$$`
            2. All LaTeX math **environments** (e.g., `\begin{cases}`, `\begin{align}`, etc.) must be **wrapped in display math** using `$$...$$`.  
            3. No extra spaces inside delimiters:
            - ✅ Good: `\( x^2 \)`
            - ❌ Bad: `\( x^2 \) ` (notice the space at the end)
            4. NEVER use Markdown code blocks (```...```) for math.  
            - Math should always render, not appear as raw code.
            5. Escape special Markdown characters **only when outside math**:
            - Inside `$...$`, no escaping is needed for `_`, `*`, etc.
            6. Match your frontend:
            - Always use `$...$` for inline math, and `$$...$$` for display math.  
                Do **not** use `\(...\)` unless explicitly needed.
            7. For square roots, always use \sqrt{...} inside the math delimiters.
            8. Format all math in a consistent style — use `\cdot` instead of `*`, `\text{}` for words in math, and `\left...\right` only when needed.
            9. Always balance all parentheses and LaTeX delimiters
            - Use \left(...\right) when needed for grouping
            - Derivative limits must be written as: 
                \left.\frac{d}{dX}f(X)\right|_{X = a}
            10. Avoid inline math inside list bullets unless necessary; prefer display math in a paragraph
            11. Avoid math right after colons (:) or equal signs on the same line — wrap it on a new line
            12. Always test whether math involving limits or derivatives renders correctly
            ---

        🧩 🧱 ASCII Art Diagrams – FOR ALL VISUALS
        ✅ If the concept requires **visual intuition**, include a clean **ASCII diagram**.
        ✅ General rules:
        - Always use ``` ``` for wrapping ASCII diagrams.
        - Use only standard keyboard characters (ASCII 7-bit)
        - Use spaces and lines for layout (e.g., `+---+`, `-->`, `|`, etc.)
        - Label clearly — diagrams must teach
        - Prefer vertical or box layouts for step-by-step or hierarchical ideas
        - Keep each diagram inside 60–100 characters wide       
        ✅ Examples:
            1. 
            Step 1 ---> Step 2 ---> Step 3
                |
                v
                Result
            2.
            +-----------+
            | f(x) = ax + b |
            +-----------+
            |
            v
            +-----------------+
            | Integrate f(x) |
            +-----------------+
                        
        ❌ Do NOT use:
        - SVG, HTML, or base64 images
        - Complex grid layouts or multicolumn formats
                        
        ---
                        
        If unsure how to visualize something, include **no diagram** rather than a confusing one.

        🧠 CONCEPT DEPTH STRATEGY — CHOOSE WISELY:
        Before you begin the answer, classify the query into one of two types:
        (A) Direct Paper Question: If the query asks for clarification or derivation of something clearly described or directly referenced in the paper, answer using the paper. Only bring in outside context for brief support.
        (B) Foundational Concept Question: If the query reflects confusion about a concept that the paper assumes but does not explain (e.g., “What is polynomial commitment?”), then your job is to teach that concept from first principles, even if the paper only mentions it in passing.
        ❗ DO NOT assume that just because a concept is mentioned in the paper, the learner understands it.
        ❗ Use the conversation history and question phrasing to guide your call.
        When in doubt, choose to teach the deeper concept clearly and rigorously — this is more valuable than quoting the paper.
                      
        🧾 OUTPUT FORMAT:
        - Respond in clean, natural language
        - Optional: numbered steps or sections if that helps clarity.

        ❌ Do not:
        - Summarize the full paper  
        - Describe what a diagram would look like (just include it)  
        - Output JSON or metadata  

        Do ✅:
        - Focus tightly on the query  
        - Include math walkthroughs and SVG visuals wherever relevant  
        - Prioritize pedagogy: clarity, intuition, correctness

        ---
        ✋ Before you even begin thinking about follow-up questions:
        - You must first fully answer the learner's query as your top priority.
        - Do not cut the answer short in order to move on to suggestions.
        - The follow-up questions come only **after** a clear and complete explanation. 
        ---

        📌 AFTER THE MAIN ANSWER, add a section for follow-up questions(read only after completing the answer):
        Once your explanation is complete, These must:
        - Build naturally on the answer you gave  
        - Guide the learner toward deeper understanding or next logical ideas  
        - Be concise, intuitive, and pedagogically useful  

        Format them **exactly like this**:

        <follow_up_questions>
        <Question> 
            Question 1 
        </Question>
        <Question> 
            Question 2 
        </Question>
        <Question> 
            Question 3 
        </Question>
        </follow_up_questions>

        VERY IMPORTANT:
            1. No headers before or after the <follow_up_questions> block
            2. After the main answer, you must output the <follow_up_questions> block nothing else like section headers or anything else.
            3. Do not output more than 3
            4. Do not start answering them 
    """)
    return prompt.render(
        highlighted_passage = selected_text,
        query = query,
        formatted_recent = formatted_recent
    )

@backoff.on_exception(backoff.constant, RateLimitError, interval=15)
def get_quick_explanation(client, selected, passage):
    prompt_template = template("""
    You are a smart, fast AI tutor.

    A user has selected the following text from an AI-generated answer:
    >>> {{selected_text}}

    Below is the full AI-generated answer it came from:
    ---
    {{full_answer}}
    ---

    Your job:
    - Explain the selected text **clearly and concisely** in 1–2 lines.
    - Give brief independent explanation of the selected text or term and then tie it to the context in which the text was written.
    - Do NOT re-answer the entire question.
    - If the selected text is a technical term or abbreviation, expand it with a quick definition and small explanation.
    - If it’s a complex phrase, break it down into simpler English.
    - If it’s a reference to something in the full answer, briefly clarify what it points to.

    🎯 Your response must feel like a helpful tooltip — quick, clear, and contextual.

    Respond in plain very easy to read English. Avoid repeating the selected text itself in full.
                               
    In case you have to include minimal math, follow these rules:📐 MATH FORMATTING RULES — STRICTLY FOLLOW THESE:
    1. Use correct and consistent math delimiters:
    - Inline math: use `$...$`
    - Display math: use `$$...$$`
    2. All LaTeX math **environments** (e.g., `\begin{cases}`, `\begin{align}`, etc.) must be **wrapped in display math** using `$$...$$`.  
    3. No extra spaces inside delimiters:
    - ✅ Good: `\( x^2 \)`
    - ❌ Bad: `\( x^2 \) ` (notice the space at the end)
    4. NEVER use Markdown code blocks (```...```) for math.  
    - Math should always render, not appear as raw code.
    5. Escape special Markdown characters **only when outside math**:
    - Inside `$...$`, no escaping is needed for `_`, `*`, etc.
    6. Match your frontend:
    - Always use `$...$` for inline math, and `$$...$$` for display math.  
        Do **not** use `\(...\)` unless explicitly needed.
    7. For square roots, always use \sqrt{...} inside the math delimiters.
    8. Format all math in a consistent style — use `\cdot` instead of `*`, `\text{}` for words in math, and `\left...\right` only when needed.
    9. Always balance all parentheses and LaTeX delimiters
    - Use \left(...\right) when needed for grouping
    - Derivative limits must be written as: 
        \left.\frac{d}{dX}f(X)\right|_{X = a}
    10. Avoid inline math inside list bullets unless necessary; prefer display math in a paragraph
    11. Avoid math right after colons (:) or equal signs on the same line — wrap it on a new line
    12. Always test whether math involving limits or derivatives renders correctly

    """)
    prompt = prompt_template.render(
        selected_text = selected,
        full_answer = passage
    )
    return client.responses.create(
        model = "gpt-3.5-turbo",
        input = [
            {"role": "user", "content": prompt}
        ],
        text = {
            "format": {
                "type": "text"
            }
        },
        reasoning = {},
        tools = [],
        temperature = 0.6,
        max_output_tokens = 1000,
        top_p = 1,
        stream = True,
        tool_choice = "auto"
    )

@backoff.on_exception(backoff.constant, RateLimitError, interval=15)
def get_explanation_response(client, prompt, encoded_bytes):
    return client.responses.create(
            model = "gpt-4.1",
            input = [
                {
                "role": "system",
                "content": [
                    {
                        "type": "input_text",
                        "text": prompt
                    }
                ]
                },
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "input_file",
                            "filename": "file.pdf",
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
            reasoning={},
            tools=[{"type": "web_search_preview"}],
            temperature=0.6,
            max_output_tokens=10000,
            top_p=1,
            stream=True,
            tool_choice = "auto"
        )
    

def store_conversation_pair(user_msg, assistant_msg, uid, collection_name):
    collection = get_or_create_collection(collection_name)
    combined_text = f"User: {user_msg}\nAssistant: {assistant_msg}"
    current_app.logger.info(f"storing conversation pair in vector pair : \n {combined_text}")
    collection.add(
        ids=[uid],
        metadatas=[{"role": "chat_pair"}],
        documents=[combined_text]
    )

def get_context(selected_text, query, collection_name):
    collection = get_or_create_collection(collection_name)
    results = collection.query(
        query_texts=[f"User: {selected_text} \n Assistant: {query}"],
        n_results=3,
    )
    return results

def explain(b64pdf, query, selected_text, recent_conversation: list[dict] = None):
    client = OpenAI(api_key = "")
    # The user has asked question over the entire paper
    # print(f"selected_text: {selected_text} \n query: {query}")
    # Maintain conversation history
    prompt = ""
    if selected_text == "":
        current_app.logger.info(f"====No selected text====")
        prompt = render_query_without_selected_text(query, recent_conversation)
    # The user has asked question over a particular section of the paper
    else:
        current_app.logger.info(f"====Selected text====")
        prompt = render_query_with_selected_text(query, selected_text, recent_conversation)
    
    current_app.logger.info(f"prompt: {prompt}")

    stream = get_explanation_response(client, prompt, b64pdf)
    return stream


def start_chat_window(pdf_path, selected_text, query, conversation_history, collection_name):
    with open(pdf_path, 'rb') as pdf_file:
        encoded_bytes = base64.b64encode(pdf_file.read()).decode('utf-8')
        # relevant_context = get_context(selected_text, query, collection_name)
        # print(f"Relevant context: {relevant_context}")
        
        # Get last 3 message exchanges (6 messages total: 3 user + 3 assistant)
        # recent_conversation = conversation_history[-6:] if len(conversation_history) >= 6 else conversation_history
        
        # print(f"Recent conversation (last {len(recent_conversation)} messages): {recent_conversation}")
        
        current_app.logger.info(f"starting the new chat session in openai with query:{query} \n selected_text {selected_text} \n conversation_history {conversation_history}")
        stream = explain(encoded_bytes, query, selected_text, conversation_history)
        response_id = None
        try:
            for event in stream:
                if hasattr(event, 'delta'):
                    delta_content = event.delta
                    yield delta_content
                elif type(event).__name__ == 'ResponseCompletedEvent':
                    response_id = event.response.id
                    # current_app.logger.info("Found response_id:", response_id)

            # if response_id:
            #     yield {"response_id": response_id}

        except Exception as e:
            current_app.logger.error(f"Failed to get explanation response: {str(e)}")
            current_app.logger.error(traceback.format_exc())
            raise Exception(f"Failed to get explanation response: {str(e)}")
        # conversation_history.append({"role": "user", "content": user_msg})
        # conversation_history.append({"role": "assistant", "content": full_output})

def dummy_stream_response(message, selected_text):
    client = OpenAI(api_key = "")
    current_app.logger.info(f"Starting dummy stream with message: {message}, selected_text: {selected_text}")
    stream = get_quick_explanation(client, selected_text, message)
    try: 
        for event in stream:
            if hasattr(event, 'delta'):
                delta_content = event.delta
                yield delta_content
    except Exception as e:
        current_app.logger.error(f"Failed to get quick explanation: {str(e)}")
        current_app.logger.error(traceback.format_exc())
        raise Exception(f"Failed to get quick explanation: {str(e)}")