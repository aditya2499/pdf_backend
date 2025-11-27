import os
import time
import schedule
import smtplib
from datetime import datetime, timedelta
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from pymongo import MongoClient
from sqlalchemy import create_engine, text
from collections import defaultdict
from app.config.config import Config

class DatabaseMonitor:
    def __init__(self):
        # Initialize MongoDB connection
        self.mongo_client = MongoClient(Config.MONGODB_URI)
        self.mongo_db = self.mongo_client.get_database()
        
        # Initialize MySQL connection
        self.mysql_engine = create_engine(
            Config.SQLALCHEMY_DATABASE_URI,
            **Config.SQLALCHEMY_ENGINE_OPTIONS
        )
        
        # Email configuration
        self.smtp_server = os.getenv('SMTP_SERVER', 'smtp.gmail.com')
        self.smtp_port = int(os.getenv('SMTP_PORT', '587'))
        self.smtp_username = os.getenv('SMTP_USERNAME')
        self.smtp_password = os.getenv('SMTP_PASSWORD')
        self.recipient_email = os.getenv('ADMIN_EMAIL')

    def get_new_users(self, last_check_time):
        """Get new users registered since last check"""
        with self.mysql_engine.connect() as conn:
            query = text("""
                SELECT id, email, created_at 
                FROM users 
                WHERE created_at > :last_check
            """)
            result = conn.execute(query, {"last_check": last_check_time})
            return [dict(row) for row in result]

    def get_new_sessions(self, last_check_time):
        """Get new sessions created since last check"""
        with self.mysql_engine.connect() as conn:
            query = text("""
                SELECT id, user_id, created_at 
                FROM sessions 
                WHERE created_at > :last_check
            """)
            result = conn.execute(query, {"last_check": last_check_time})
            return [dict(row) for row in result]

    def get_new_pdfs(self, last_check_time):
        """Get new PDFs uploaded since last check"""
        with self.mysql_engine.connect() as conn:
            query = text("""
                SELECT id, user_id, filename, created_at 
                FROM documents 
                WHERE created_at > :last_check
            """)
            result = conn.execute(query, {"last_check": last_check_time})
            return [dict(row) for row in result]

    def get_new_messages(self, last_check_time):
        """Get new messages since last check"""
        messages = self.mongo_db.messages.find({
            "created_at": {"$gt": last_check_time}
        })
        return list(messages)

    def _organize_by_user(self, users, sessions, pdfs, messages):
        """Organize all activities by user"""
        user_activities = defaultdict(lambda: {
            'user_info': None,
            'sessions': [],
            'pdfs': [],
            'messages': []
        })

        # Add user information
        for user in users:
            user_activities[user['id']]['user_info'] = user

        # Add sessions
        for session in sessions:
            user_activities[session['user_id']]['sessions'].append(session)

        # Add PDFs
        for pdf in pdfs:
            user_activities[pdf['user_id']]['pdfs'].append(pdf)

        # Add messages
        for message in messages:
            user_id = message.get('user_id')
            if user_id:
                user_activities[user_id]['messages'].append(message)

        return user_activities

    def _format_user_activity(self, user_id, activity_data):
        """Format a single user's activity"""
        user_info = activity_data['user_info']
        if not user_info:
            return f"User ID: {user_id} (No user info available)"

        report = f"""
User: {user_info['email']} (ID: {user_id})
Registered: {user_info['created_at']}

Sessions ({len(activity_data['sessions'])}):
{self._format_sessions(activity_data['sessions'])}

PDFs Uploaded ({len(activity_data['pdfs'])}):
{self._format_pdfs(activity_data['pdfs'])}

Messages ({len(activity_data['messages'])}):
{self._format_messages(activity_data['messages'])}
"""
        return report

    def generate_report(self, last_check_time):
        """Generate a comprehensive report of all new activities grouped by user"""
        new_users = self.get_new_users(last_check_time)
        new_sessions = self.get_new_sessions(last_check_time)
        new_pdfs = self.get_new_pdfs(last_check_time)
        new_messages = self.get_new_messages(last_check_time)

        # Organize all activities by user
        user_activities = self._organize_by_user(new_users, new_sessions, new_pdfs, new_messages)

        # Generate the report header
        report = f"""
Database Activity Report
Generated at: {datetime.now()}
Period: {last_check_time} to {datetime.now()}

Total New Users: {len(new_users)}
Total New Sessions: {len(new_sessions)}
Total New PDFs: {len(new_pdfs)}
Total New Messages: {len(new_messages)}

{'='*50}
"""

        # Add each user's activity
        for user_id, activity_data in user_activities.items():
            report += self._format_user_activity(user_id, activity_data)
            report += "\n" + "="*50 + "\n"

        return report

    def _format_sessions(self, sessions):
        if not sessions:
            return "  No new sessions"
        return "\n".join([f"  - Session {session['id']} at {session['created_at']}" for session in sessions])

    def _format_pdfs(self, pdfs):
        if not pdfs:
            return "  No new PDFs"
        return "\n".join([f"  - {pdf['filename']} at {pdf['created_at']}" for pdf in pdfs])

    def _format_messages(self, messages):
        if not messages:
            return "  No new messages"
        return "\n".join([f"  - {msg.get('content', '')[:50]}... at {msg.get('created_at')}" for msg in messages])

    def send_email_report(self, report):
        """Send the report via email"""
        if not all([self.smtp_username, self.smtp_password, self.recipient_email]):
            print("Email configuration incomplete. Skipping email send.")
            return

        msg = MIMEMultipart()
        msg['From'] = self.smtp_username
        msg['To'] = self.recipient_email
        msg['Subject'] = f"Database Activity Report - {datetime.now().strftime('%Y-%m-%d %H:%M')}"

        msg.attach(MIMEText(report, 'plain'))

        try:
            with smtplib.SMTP(self.smtp_server, self.smtp_port) as server:
                server.starttls()
                server.login(self.smtp_username, self.smtp_password)
                server.send_message(msg)
            print("Report email sent successfully")
        except Exception as e:
            print(f"Failed to send email: {str(e)}")

    def check_and_report(self):
        """Main function to check databases and generate report"""
        last_check_time = datetime.now() - timedelta(hours=4)
        report = self.generate_report(last_check_time)
        self.send_email_report(report)

def main():
    monitor = DatabaseMonitor()
    
    # Schedule the check every 4 hours
    schedule.every(4).hours.do(monitor.check_and_report)
    
    # Run immediately on startup
    monitor.check_and_report()
    
    # Keep the script running
    while True:
        schedule.run_pending()
        time.sleep(60)

if __name__ == "__main__":
    main() 