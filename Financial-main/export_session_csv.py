import os
import csv
import psycopg2
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

def export_session_to_csv(session_title, output_file):
    # Database connection parameters
    # Note: Using localhost and port 5433 because Postgres is mapped to 5433 in docker-compose
    host = "localhost" 
    port = 5433 # int(os.getenv("POSTGRES_PORT", "5433"))
    user = os.getenv("POSTGRES_USER", "raguser")
    password = os.getenv("POSTGRES_PASSWORD", "ragpass123")
    dbname = os.getenv("POSTGRES_DB", "ragdb")

    conn = None
    try:
        conn = psycopg2.connect(
            host=host,
            port=port,
            user=user,
            password=password,
            dbname=dbname
        )
        cur = conn.cursor()

        # 1. Find the session ID
        print(f"Searching for session: '{session_title}'...")
        cur.execute("SELECT id FROM sessions WHERE title = %s", (session_title,))
        row = cur.fetchone()
        
        if not row:
            # Try fuzzy search if exact match fails
            cur.execute("SELECT id, title FROM sessions WHERE title ILIKE %s", (f"%{session_title}%",))
            row = cur.fetchone()
            if row:
                print(f"Found similar session: '{row[1]}'")
            else:
                print(f"Error: Session '{session_title}' not found.")
                # List available sessions to help debug
                cur.execute("SELECT title FROM sessions LIMIT 20")
                titles = cur.fetchall()
                print("Available sessions:", [t[0] for t in titles if t[0]])
                return

        session_id = row[0]
        print(f"Found session ID: {session_id}")

        # 2. Fetch all messages for the session
        cur.execute("""
            SELECT role, content 
            FROM chat_messages 
            WHERE session_id = %s 
            ORDER BY created_at ASC
        """, (session_id,))
        messages = cur.fetchall()

        if not messages:
            print("No messages found in this session.")
            return

        # 3. Pair questions (user) and answers (assistant)
        data = []
        current_question = None
        
        for role, content in messages:
            if role == "user":
                current_question = content
            elif role == "assistant" and current_question is not None:
                data.append({"question": current_question, "answer": content})
                current_question = None # Reset for next pair

        # 4. Write to CSV
        with open(output_file, 'w', newline='', encoding='utf-8-sig') as csvfile:
            fieldnames = ['question', 'answer']
            writer = csv.DictWriter(csvfile, fieldnames=fieldnames)
            writer.writeheader()
            for entry in data:
                writer.writerow(entry)

        print(f"Successfully exported {len(data)} Q&A pairs to {output_file}")

    except Exception as e:
        print(f"An error occurred: {e}")
    finally:
        if conn:
            conn.close()

if __name__ == "__main__":
    target_title = "نسبة نمو الأرباح"
    output_filename = "نسبة_نمو_الارباح.csv"
    export_session_to_csv(target_title, output_filename)
