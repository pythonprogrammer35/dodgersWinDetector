import requests
from datetime import date, timedelta
from dotenv import load_dotenv


import smtplib
from email.mime.text import MIMEText


BASE_URL = "https://statsapi.mlb.com/api/v1"

#Need to work on date selecting function

def targetDate():
    yesterday = date.today() - timedelta(days=2)
    yesterday_str = yesterday.isoformat()

    return yesterday_str

def sendNotification(didWin):
    # Email account settings
    SENDER_EMAIL = "dodgerbot90@gmail.com"
    APP_PASSWORD = 

    RECIPIENT_SMS_EMAILS = ["braedoncollett@gmail.com", "minhtnnguyen0508@gmail.com", "alvarez.erick1597@gmail.com", "camden.alfon@gmail.com", "richardhuynh204@csu.fullerton.edu"]
    subject = "DodgerWin!"
    if(didWin == "win"):
        body = "Dodgers won at home Yesterday!"
    else:
        body = "Dodgers did not win at home yesterday :("
    
    
    
    for email in RECIPIENT_SMS_EMAILS:
        msg = MIMEText(body)
        msg["From"] = SENDER_EMAIL
        msg["To"] = email
        msg["Subject"] = subject
        with smtplib.SMTP_SSL("smtp.gmail.com", 465) as server:
            server.login(SENDER_EMAIL, APP_PASSWORD)
            server.sendmail(SENDER_EMAIL, email, msg.as_string())
        print("Email sent!")

yesterday = targetDate()

schedule_resp = requests.get(
    f"{BASE_URL}/schedule",
    params={"sportId": 1, "date": yesterday}
)
schedule_data = schedule_resp.json()

#Check if we won at home

def lambda_handler(event, context):
    winOrLose = "Lost"
    for date in schedule_data.get("dates", []):
        for game in date.get("games", []):
            
            away = game["teams"]["away"]["team"]["name"]
            home = game["teams"]["home"]["team"]["name"]

            if(home == "Los Angeles Dodgers"):
                print("true")
                
                if(game['teams']['home']['isWinner'] == True):
                    print("we won")
                    winOrLose = "win"
                    
            print(f"{away} @ {home} (GamePK: {game['gamePk']})")
    sendNotification(winOrLose)
    return {"statusCode": 200, "body": "Success"}
