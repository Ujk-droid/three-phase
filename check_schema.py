#!/usr/bin/env python3
"""
Script to check and fix the database schema
"""

import os
import sys
from pathlib import Path

# Add the backend directory to the path
backend_dir = Path(__file__).parent
sys.path.insert(0, str(backend_dir))

from dotenv import load_dotenv
from sqlalchemy import create_engine, text

# Load environment variables
load_dotenv()

# Get database URL from environment
DATABASE_URL = os.getenv("DATABASE_URL")
if not DATABASE_URL:
    print("ERROR: DATABASE_URL environment variable is required")
    sys.exit(1)

print(f"Using database URL: {DATABASE_URL}")

# Create engine
try:
    engine = create_engine(DATABASE_URL)
    print("Engine created successfully")
except Exception as e:
    print(f"Error creating engine: {e}")
    sys.exit(1)

def check_and_fix_schema():
    """Check and fix the database schema"""
    try:
        with engine.connect() as conn:
            # Check columns in message table
            print("Checking message table columns...")
            try:
                message_columns = conn.execute(text("""
                    SELECT column_name, is_nullable, data_type
                    FROM information_schema.columns
                    WHERE table_name = 'message'
                    ORDER BY ordinal_position;
                """)).fetchall()
                
                print("Current message table columns:")
                for col in message_columns:
                    print(f"  - {col.column_name}: {col.data_type}, nullable={col.is_nullable}")
                
                # Check if role column exists in message table
                role_column_exists = any(col.column_name == 'role' for col in message_columns)
                if not role_column_exists:
                    print("Adding 'role' column to message table...")
                    conn.execute(text("ALTER TABLE message ADD COLUMN role VARCHAR(50) NOT NULL DEFAULT 'user';"))
                    conn.commit()
                    print("Successfully added 'role' column to message table.")
                else:
                    print("'role' column already exists in message table.")
            except Exception as e:
                print(f"Error checking message table: {e}")
            
            # Check columns in conversation table
            print("\nChecking conversation table columns...")
            try:
                conversation_columns = conn.execute(text("""
                    SELECT column_name, is_nullable, data_type
                    FROM information_schema.columns
                    WHERE table_name = 'conversation'
                    ORDER BY ordinal_position;
                """)).fetchall()
                
                print("Current conversation table columns:")
                for col in conversation_columns:
                    print(f"  - {col.column_name}: {col.data_type}, nullable={col.is_nullable}")
                
                # Check if title column exists in conversation table
                title_column_exists = any(col.column_name == 'title' for col in conversation_columns)
                if not title_column_exists:
                    print("Adding 'title' column to conversation table...")
                    conn.execute(text("ALTER TABLE conversation ADD COLUMN title TEXT NOT NULL DEFAULT 'New Conversation';"))
                    conn.commit()
                    print("Successfully added 'title' column to conversation table.")
                else:
                    print("'title' column already exists in conversation table.")
                    
                    # Check if title column allows NULL values
                    title_col_info = next((col for col in conversation_columns if col.column_name == 'title'), None)
                    if title_col_info and title_col_info.is_nullable == 'YES':
                        print("Updating title column to be NOT NULL and fixing existing records...")
                        # Update any null titles to have a default value
                        conn.execute(text("UPDATE conversation SET title = 'New Conversation' WHERE title IS NULL OR title = '';"))
                        
                        # Alter the column to be NOT NULL
                        conn.execute(text("ALTER TABLE conversation ALTER COLUMN title SET NOT NULL;"))
                        conn.commit()
                        print("Successfully updated title column to be NOT NULL.")
            except Exception as e:
                print(f"Error checking conversation table: {e}")
    except Exception as e:
        print(f"Error connecting to database: {e}")
        sys.exit(1)

if __name__ == "__main__":
    print("Checking and fixing database schema...")
    check_and_fix_schema()
    print("Database schema check completed successfully!")