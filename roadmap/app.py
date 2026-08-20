import os
import re
import json
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from email.errors import MessageError
from flask import Flask, request, jsonify
import PyPDF2
from dotenv import load_dotenv
from openai import OpenAI

# Load variables from .env
load_dotenv()

# Fetch the Groq API key
api_key = os.getenv("GROQ_API_KEY")

if not api_key:
    raise ValueError("GROQ_API_KEY is missing in .env")

# Create OpenAI client pointing to Groq's endpoint
client = OpenAI(
    api_key=api_key,
    base_url="https://api.groq.com/openai/v1"
)

# Use the specific Groq model requested
model = "openai/gpt-oss-120b"

app = Flask(__name__, static_folder='.', static_url_path='')

# Pre-compile regex for O(1) email validation checks
EMAIL_REGEX = re.compile(r"^[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+$")

def send_roadmap_email(recipient_email: str, roadmap_data: list, student_info: dict = None) -> tuple[bool, str]:
    """
    Constructs an HTML-styled email and sends it via Gmail SMTP SSL.
    Time Complexity: O(M) where M is the total character length of the roadmap steps.
    Space Complexity: O(M) to construct the MIME multipart object and HTML template string in memory.
    """
    sender_email = os.getenv("SENDER_EMAIL")
    raw_password = os.getenv("SENDER_APP_PASSWORD")

    if not sender_email or not raw_password:
        return False, "SMTP configuration missing in server environment variables."

    # Automatically sanitize app password to prevent SMTP auth errors
    sender_pwd = raw_password.replace(" ", "")

    if not EMAIL_REGEX.match(recipient_email):
        return False, "Invalid recipient email address format."

    # Build HTML cards for each step in the roadmap
    steps_html = ""
    for idx, step in enumerate(roadmap_data, 1):
        title = step.get('title', f'Step {idx}')
        desc = step.get('desc', 'No details provided.')
        steps_html += f"""
        <div style="background-color: #ffffff; border-left: 4px solid #ef4444; border-radius: 6px; padding: 16px; margin-bottom: 16px; box-shadow: 0 1px 3px rgba(0,0,0,0.08);">
            <h3 style="margin-top: 0; color: #111827; font-size: 18px;">{title}</h3>
            <p style="margin-bottom: 0; color: #374151; line-height: 1.6; font-size: 14px;">{desc}</p>
        </div>
        """

    meta_info = ""
    if student_info:
        meta_info = f"""
        <p style="color: #6b7280; font-size: 13px; margin-bottom: 20px;">
            Target Profile: {student_info.get('branch', 'Engineering')} | Year {student_info.get('year', 'N/A')} | {student_info.get('college', 'College')}
        </p>
        """

    html_content = f"""
    <!DOCTYPE html>
    <html>
    <head>
        <meta charset="utf-8">
    </head>
    <body style="font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif; background-color: #f3f4f6; margin: 0; padding: 24px;">
        <div style="max-width: 600px; margin: 0 auto; background-color: #f9fafb; border-radius: 8px; padding: 24px; border: 1px solid #e5e7eb;">
            <h1 style="color: #dc2626; margin-top: 0; font-size: 22px;">🔥 Placement Coordinator Roadmap</h1>
            {meta_info}
            <div>
                {steps_html}
            </div>
            <hr style="border: none; border-top: 1px solid #e5e7eb; margin: 24px 0;">
            <p style="font-size: 12px; color: #9ca3af; text-align: center; margin: 0;">
                Generated automatically by your AI Placement Coordinator Webapp.
            </p>
        </div>
    </body>
    </html>
    """

    msg = MIMEMultipart("alternative")
    msg['From'] = f"Placement Coordinator <{sender_email}>"
    msg['To'] = recipient_email
    msg['Subject'] = "Your Brutal AI Career Roadmap & Action Plan"
    msg.attach(MIMEText(html_content, "html"))

    try:
        # 465 is the standard port for SMTP over SSL
        with smtplib.SMTP_SSL("smtp.gmail.com", 465) as smtp_server:
            smtp_server.login(sender_email, sender_pwd)
            smtp_server.send_message(msg)
        return True, "Email sent successfully."
    except smtplib.SMTPAuthenticationError:
        return False, "SMTP authentication failed. Verify Google App Password in .env."
    except (smtplib.SMTPException, MessageError, ConnectionError) as e:
        return False, f"SMTP delivery failure: {str(e)}"

@app.route('/')
def index():
    # Serves your frontend file
    return app.send_static_file('index.html')

@app.route('/api/generate_roadmap', methods=['POST'])
def generate_roadmap():
    # 1. Fetch form data
    college = request.form.get('college', 'Unknown')
    branch = request.form.get('branch', 'Unknown')
    year = request.form.get('year', 'Unknown')
    ego = request.form.get('stand', 'Unknown')
    target_email = request.form.get('email', '').strip()

    # 2. Extract PDF Text if a file was uploaded
    resume_text = "No resume uploaded."
    if 'resume' in request.files:
        file = request.files['resume']
        if file.filename != '':
            try:
                pdf_reader = PyPDF2.PdfReader(file)
                resume_text = ""
                for page in pdf_reader.pages:
                    extracted = page.extract_text()
                    if extracted:
                        resume_text += extracted
            except Exception as e:
                print(f"Failed to read PDF: {e}")
                resume_text = "[Failed to read PDF file]"

    # 3. Define the AI Persona and Strict JSON Prompt
    system_prompt = """You are a savage, brutal placement coordinator. 
    Provide a detailed, step-by-step roadmap to get a job. Roast them based on their inputs AND their resume text.
    If their resume is terrible, call out their lack of projects. If they are studying computer engineering, explicitly tell them to build hardcore projects like a data compression engine to optimize CPU usage instead of standard to-do apps.
    
    YOU MUST RESPOND ONLY IN VALID JSON FORMAT. Do not include markdown blocks or conversational text. Format exactly like this:
    [
        {"title": "Step 1: Resume Roast", "desc": "Your roast here"},
        {"title": "Step 2: Skill Up", "desc": "Your advice here"}
    ]
    Generate 4 to 5 steps."""
    
    user_prompt = f"I am a student at {college}, studying {branch}. I am in my {year} year. I consider my skill level as: {ego}.\n\nHere is the text from my resume:\n{resume_text}\n\nGive me my JSON roadmap."

    try:
        # Send request to Groq using the OpenAI SDK
        response = client.chat.completions.create(
            model=model,
            messages=[
                {
                    "role": "system",
                    "content": system_prompt
                },
                {
                    "role": "user",
                    "content": user_prompt
                }
            ],
            temperature=0.7,
            max_tokens=1024
        )
        
        # Print only the model response for debugging
        ai_message = response.choices[0].message.content
        print("\n--- RAW AI RESPONSE ---")
        print(ai_message)
        print("-----------------------\n")
        
        # 4. Bulletproof JSON Extraction
        start_idx = ai_message.find('[')
        end_idx = ai_message.rfind(']') + 1
        
        if start_idx != -1 and end_idx != 0:
            json_string = ai_message[start_idx:end_idx]
        else:
            json_string = ai_message # Fallback

        try:
            timeline_data = json.loads(json_string)
        except json.JSONDecodeError:
            print(f"JSON PARSE ERROR. The cleaned string was:\n{json_string}")
            return jsonify({"status": "error", "message": "AI failed to format JSON. Try again."}), 500
            
        # 5. Optional inline email delivery if email is provided during generation
        email_dispatched = False
        email_status_msg = ""
        if target_email:
            student_info = {"college": college, "branch": branch, "year": year}
            success, msg = send_roadmap_email(target_email, timeline_data, student_info)
            email_dispatched = success
            email_status_msg = msg

        return jsonify({
            "status": "success", 
            "roadmap": timeline_data,
            "email_sent": email_dispatched,
            "email_message": email_status_msg
        })
    
    except Exception as e:
        print(f"API ERROR: {str(e)}")
        return jsonify({"status": "error", "message": f"Failed to get AI response: {str(e)}"}), 500

@app.route('/api/send_roadmap_email', methods=['POST'])
def handle_send_email():
    """
    Dedicated endpoint to send a generated roadmap to any target email on demand.
    """
    data = request.get_json()
    if not data:
        return jsonify({"status": "error", "message": "Missing JSON payload."}), 400

    target_email = data.get('email', '').strip()
    roadmap_data = data.get('roadmap', [])
    student_info = data.get('student_info', {})

    if not target_email:
        return jsonify({"status": "error", "message": "Recipient email address is required."}), 400

    if not roadmap_data or not isinstance(roadmap_data, list):
        return jsonify({"status": "error", "message": "Invalid or empty roadmap data provided."}), 400

    success, msg = send_roadmap_email(target_email, roadmap_data, student_info)
    if success:
        return jsonify({"status": "success", "message": f"Roadmap successfully sent to {target_email}!"}), 200
    else:
        return jsonify({"status": "error", "message": msg}), 500

if __name__ == '__main__':
    print("🚀 GOAT Server running on http://127.0.0.1:5000")
    app.run(debug=True, port=5000)