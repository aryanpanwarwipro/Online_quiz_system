
#!/usr/bin/env python3
import smtplib
from email.mime.text import MIMEText

def send_email(winner_name, score, recipient_email='winner@example.com'):
    """
    Mocked email sender used by the quiz server.
    Replace SMTP settings below to send real emails.
    """
    msg = MIMEText(f"Congratulations {winner_name}! You won the quiz with {score} points.")
    msg['Subject'] = 'Quiz Winner Notification'
    msg['From'] = 'quiz@system.com'
    msg['To'] = recipient_email

    # Mocked output so your server logs show the intent
    print(f"[MOCK] Sending email to {recipient_email}: {msg.get_payload()}")

    # To actually send email (requires SMTP setup):
    # with smtplib.SMTP('smtp.example.com', 587) as server:
    #     server.starttls()
    #     server.login('user', 'pass')
    #     server.send_message(msg)
