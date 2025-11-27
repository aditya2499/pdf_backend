from PyPDF2 import PdfReader
from flask import current_app
from app.services.openai_service import OpenAIService
import time

def process_pdf_with_openai(file_path):
    """
    Process a PDF file with OpenAI API using file upload and assistant
    Returns the AI's response
    """
    try:
        openai_service = OpenAIService()
        
        current_app.logger.info(f"Starting PDF processing for file: {file_path}")
        
        # Upload file to OpenAI
        file_info = openai_service.upload_file(file_path)
        current_app.logger.info(f"File uploaded to OpenAI with ID: {file_info['file_id']}")

        response_data = openai_service.client.responses.create(
            model = "gpt-4.1-2025-04-14",
            input = [
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "input_file",
                            "file_id": file_info['file_id']
                        },
                        {
                            "type": "input_text",
                            "text": "From now on, write as if you were technical writer explaining the given pdf as a blog. Use a curious, first‑person, conversational style (“I noticed…”, “Have you ever…?”), sprinkle in informal asides, rhetorical questions, and intuitive analogies, but never sacrifice mathematical precision. Make it feel like a friendly deep‑dive—mixing “I” and “we” commentary—with clear definitions and occasional hand‑wavy intuitions before diving into the formalism. Also try to derive each and every mathematical equation from basics and first principle. Dont give a high level checklist of anything, I want you to derive everything from first principles, its fine if something is covered before you can refer to that section. You cant just glaze over anything you have to tackle and explain everything in depth.\n\nThis is the general approach you should follow:\n1. list all the concepts used in this paper, all the stuff reader needs to have context to before reading this paper.\n2. Write a section on all those fundamentals, giving good in depth technical explanations of all the concepts you figured out above with easy examples if possible\n3. After you have explained all the prerequisite concepts you can then stitch them all together and explain the paper, but even while explaining you need to derive every mathematical equation from first principles.\n4. Reevaluate the blogpost again you wrote as a person who doesn't know anything about the concepts used in this paper, and do you think your blog post is enough for that person to understand the paper in depth only using the blogpost you wrote. \n4. After reevaluating incorporate all your feedback\n5. After all this give final writeup as an html \n\nI dont want any other ouput other than final html file and dont add any styling to it. It is to be injected into a website"
                        }
                    ]
                }
            ],
            temperature=1,
            max_output_tokens=32768,
            top_p=1,
            store=True
        )

        print(response_data)

        current_app.logger.info("PDF processing completed successfully")

        return response_data

    #     # Create an assistant with access to the file
    #     assistant_info = openai_service.create_assistant(
    #         name="PDF Analyzer",
    #         instructions="""You are an expert at analyzing PDF documents. Please provide:
    #         1. A comprehensive analysis of the content
    #         2. Key topics and main points
    #         3. Important insights and recommendations
    #         4. Study questions to test understanding
    #         Please structure your response clearly with appropriate headings.""",
    #         file_ids=[file_info['file_id']]
    #     )

    #     # Create a thread and run with initial message
    #     thread_info = openai_service.create_thread_and_run(
    #         assistant_id=assistant_info['assistant_id'],
    #         user_message="Please analyze this PDF document and provide a comprehensive response."
    #     )

    #     # Poll for completion
    #     max_retries = 60  # Maximum number of retries (30 seconds)
    #     retry_count = 0
    #     while retry_count < max_retries:
    #         run_status = openai_service.get_run_status(
    #             thread_id=thread_info['thread_id'],
    #             run_id=thread_info['run_id']
    #         )
            
    #         if run_status['status'] == 'completed':
    #             # Get the assistant's response
    #             response = run_status['messages'][-1]['content']  # Get the last assistant message
                
    #             # Clean up - delete the uploaded file
    #             openai_service.delete_file(file_info['file_id'])
                
    #             return {
    #                 "analysis": response,
    #                 "file_info": {
    #                     "file_id": file_info['file_id'],
    #                     "filename": file_info['filename']
    #                 }
    #             }
            
    #         elif run_status['status'] == 'failed':
    #             raise Exception("Assistant failed to process the document")
            
    #         # Wait before checking again
    #         time.sleep(0.5)
    #         retry_count += 1

    #     raise Exception("Timeout waiting for assistant to process document")

    except Exception as e:
        current_app.logger.error(f"Error processing PDF with OpenAI: {str(e)}")
        # Attempt to clean up the file if it was uploaded
        # if 'file_info' in locals() and 'file_id' in file_info:
        #     try:
        #         openai_service.delete_file(file_info['file_id'])
        #     except:
        #         pass
        raise Exception("Failed to process PDF with OpenAI")
