import openai 
from flask import current_app
import os
from functools import lru_cache
from typing import Optional, Dict, List, Generator
import json

class OpenAIService:
    """
    Singleton service for OpenAI API interactions.
    Handles all communication with OpenAI's API endpoints.
    """
    _instance = None
    _client = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super(OpenAIService, cls).__new__(cls)
            cls._instance._initialize_client()
        return cls._instance

    def _initialize_client(self):
        """Initialize the OpenAI client with API key"""
        if not self._client:
            api_key = os.getenv('OPENAI_API_KEY')
            if not api_key:
                raise ValueError("OpenAI API key not found in environment variables")
            self._client = openai.OpenAI(api_key=api_key)

    @property
    def client(self):
        """Get the OpenAI client instance"""
        return self._client

    @lru_cache(maxsize=1)
    def get_default_system_prompt(self) -> str:
        """Get the default system prompt for PDF analysis"""
        return "You are a helpful assistant that analyzes PDF documents and provides insights."

    def analyze_text(self, text: str, custom_prompt: Optional[str] = None) -> str:
        """
        Analyze text content using OpenAI's API
        Args:
            text: The text content to analyze
            custom_prompt: Optional custom prompt to use instead of default
        Returns:
            str: The AI's analysis
        """
        try:
            # Truncate text if too long (OpenAI has token limits)
            max_chars = 15000  # Approximate limit for safety
            if len(text) > max_chars:
                text = text[:max_chars] + "..."

            # Use custom prompt if provided, otherwise use default
            if not custom_prompt:
                custom_prompt = f"""Please analyze this content and provide:
                1. A brief summary (2-3 sentences)
                2. Main topics or key points (up to 5)
                3. Any notable insights or recommendations

                Content:
                {text}
                """

            response = self.client.chat.completions.create(
                model="gpt-3.5-turbo",
                messages=[
                    {"role": "system", "content": self.get_default_system_prompt()},
                    {"role": "user", "content": custom_prompt}
                ],
                max_tokens=500,
                temperature=0.7
            )

            return response.choices[0].message.content

        except Exception as e:
            current_app.logger.error(f"Error in OpenAI analysis: {str(e)}")
            raise Exception("Failed to analyze content with OpenAI")

    def generate_questions(self, text: str, num_questions: int = 5) -> str:
        """
        Generate questions based on the content
        Args:
            text: The text content to generate questions from
            num_questions: Number of questions to generate
        Returns:
            str: Generated questions
        """
        try:
            prompt = f"""Based on the following content, generate {num_questions} thought-provoking questions 
            that test understanding of the key concepts. Include a mix of factual and analytical questions.

            Content:
            {text[:15000]}  # Truncate if too long
            """

            response = self.client.chat.completions.create(
                model="gpt-3.5-turbo",
                messages=[
                    {"role": "system", "content": "You are an expert at creating educational questions."},
                    {"role": "user", "content": prompt}
                ],
                max_tokens=500,
                temperature=0.7
            )

            return response.choices[0].message.content

        except Exception as e:
            current_app.logger.error(f"Error generating questions: {str(e)}")
            raise Exception("Failed to generate questions with OpenAI")

    def summarize_text(self, text: str, max_length: int = 200) -> str:
        """
        Generate a concise summary of the text
        Args:
            text: The text to summarize
            max_length: Approximate maximum length of summary in words
        Returns:
            str: Generated summary
        """
        try:
            prompt = f"""Please provide a clear and concise summary of the following content in about {max_length} words.
            Focus on the main points and key takeaways.

            Content:
            {text[:15000]}  # Truncate if too long
            """

            response = self.client.chat.completions.create(
                model="gpt-3.5-turbo",
                messages=[
                    {"role": "system", "content": "You are an expert at summarizing complex information clearly and concisely."},
                    {"role": "user", "content": prompt}
                ],
                max_tokens=300,
                temperature=0.5
            )

            return response.choices[0].message.content

        except Exception as e:
            current_app.logger.error(f"Error generating summary: {str(e)}")
            raise Exception("Failed to generate summary with OpenAI")

    def upload_file(self, file_path: str) -> Dict:
        """
        Upload a file to OpenAI for analysis
        Args:
            file_path: Path to the file to upload
        Returns:
            Dict: File information including file_id
        """
        try:
            with open(file_path, "rb") as file:
                response = self.client.files.create(
                    file=file,
                    purpose="assistants"
                )
                return {
                    "file_id": response.id,
                    "filename": response.filename,
                    "bytes": response.bytes,
                    "created_at": response.created_at,
                    "status": response.status
                }
        except Exception as e:
            current_app.logger.error(f"Error uploading file to OpenAI: {str(e)}")
            raise Exception("Failed to upload file to OpenAI")

    def delete_file(self, file_id: str) -> bool:
        """
        Delete a file from OpenAI
        Args:
            file_id: The ID of the file to delete
        Returns:
            bool: True if deletion was successful
        """
        try:
            response = self.client.files.delete(file_id)
            return response.deleted
        except Exception as e:
            current_app.logger.error(f"Error deleting file from OpenAI: {str(e)}")
            return False

    def list_files(self) -> List[Dict]:
        """
        List all files uploaded to OpenAI
        Returns:
            List[Dict]: List of file information
        """
        try:
            response = self.client.files.list()
            return [{
                "file_id": file.id,
                "filename": file.filename,
                "bytes": file.bytes,
                "created_at": file.created_at,
                "status": file.status
            } for file in response.data]
        except Exception as e:
            current_app.logger.error(f"Error listing OpenAI files: {str(e)}")
            raise Exception("Failed to list OpenAI files")

    def create_assistant(self, name: str, instructions: str, file_ids: List[str]) -> Dict:
        """
        Create an assistant with access to specific files
        Args:
            name: Name of the assistant
            instructions: Instructions for the assistant
            file_ids: List of file IDs to attach to the assistant
        Returns:
            Dict: Assistant information
        """
        try:
            response = self.client.beta.assistants.create(
                name=name,
                instructions=instructions,
                model="gpt-4-turbo-preview",
                tools=[{"type": "retrieval"}],
                file_ids=file_ids
            )
            return {
                "assistant_id": response.id,
                "name": response.name,
                "created_at": response.created_at
            }
        except Exception as e:
            current_app.logger.error(f"Error creating OpenAI assistant: {str(e)}")
            raise Exception("Failed to create OpenAI assistant")

    def create_thread_and_run(self, assistant_id: str, user_message: str) -> Dict:
        """
        Create a thread and run it with the assistant
        Args:
            assistant_id: ID of the assistant to use
            user_message: Initial message from the user
        Returns:
            Dict: Thread and run information
        """
        try:
            # Create a thread
            thread = self.client.beta.threads.create()

            # Add a message to the thread
            self.client.beta.threads.messages.create(
                thread_id=thread.id,
                role="user",
                content=user_message
            )

            # Run the assistant
            run = self.client.beta.threads.runs.create(
                thread_id=thread.id,
                assistant_id=assistant_id
            )

            return {
                "thread_id": thread.id,
                "run_id": run.id
            }
        except Exception as e:
            current_app.logger.error(f"Error creating thread and run: {str(e)}")
            raise Exception("Failed to create thread and run")

    def get_run_status(self, thread_id: str, run_id: str) -> Dict:
        """
        Get the status of a run
        Args:
            thread_id: ID of the thread
            run_id: ID of the run
        Returns:
            Dict: Run status and messages if completed
        """
        try:
            run = self.client.beta.threads.runs.retrieve(
                thread_id=thread_id,
                run_id=run_id
            )

            if run.status == "completed":
                messages = self.client.beta.threads.messages.list(
                    thread_id=thread_id
                )
                return {
                    "status": run.status,
                    "messages": [
                        {
                            "role": msg.role,
                            "content": msg.content[0].text.value
                        }
                        for msg in messages.data
                    ]
                }
            
            return {"status": run.status}

        except Exception as e:
            current_app.logger.error(f"Error getting run status: {str(e)}")
            raise Exception("Failed to get run status")

    def stream_chat_completion(self, messages: List[Dict[str, str]]) -> Generator[str, None, None]:
        """
        Stream a chat completion response from OpenAI
        Args:
            messages: List of message dictionaries with 'role' and 'content'
        Yields:
            str: Chunks of the generated response
        """
        try:
            # Add system message if not present
            # if not any(msg.get('role') == 'system' for msg in messages):
            #     messages.insert(0, {
            #         "role": "system",
            #         "content": self.get_default_system_prompt()
            #     })
            # messages = []
            # messages.append({"role": "user", "content": "explain me derivation of the formula of the area of a circle"})
            stream = self.client.chat.completions.create(
                model="gpt-3.5-turbo",
                messages=messages,
                stream=True,
                temperature=0.7
            )

            for chunk in stream:
                if chunk.choices[0].delta.content is not None:
                    yield chunk.choices[0].delta.content

        except Exception as e:
            current_app.logger.error(f"Error in streaming chat completion: {str(e)}")
            raise Exception(f"Failed to stream chat completion: {str(e)}") 