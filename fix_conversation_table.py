#!/usr/bin/env python3
"""
Script to fix the conversation table by adding the title column if it doesn't exist
"""

import os
import sys
from pathlib import Path
from dotenv import load_dotenv
from sqlalchemy import create_engine, text
from sqlmodel import SQLModel
from models import Conversation

# Load environment variables
load_dotenv()

# Get database URL from environment
DATABASE_URL = os.getenv("DATABASE_URL")
if not DATABASE_URL:
    raise ValueError("DATABASE_URL environment variable is required")

# Create engine
engine = create_engine(DATABASE_URL)

def add_title_column_if_missing():
    """Add title column to conversation table if it doesn't exist"""
    with engine.connect() as conn:
        # Check if title column exists in conversation table
        result = conn.execute(text("""
            SELECT column_name 
            FROM information_schema.columns 
            WHERE table_name = 'conversation' AND column_name = 'title'
        """))
        
        if result.fetchone() is None:
            # Column doesn't exist, add it
            print("Adding 'title' column to conversation table...")
            conn.execute(text("ALTER TABLE conversation ADD COLUMN title TEXT NOT NULL DEFAULT 'New Conversation';"))
            conn.commit()
            print("Successfully added 'title' column to conversation table.")
        else:
            print("'title' column already exists in conversation table.")

def recreate_table_with_title():
    """Alternative approach: recreate the conversation table with the title column"""
    with engine.connect() as conn:
        # Get current conversations
        result = conn.execute(text("SELECT id, user_id, created_at FROM conversation;"))
        conversations = result.fetchall()
        
        # Drop the current conversation table
        print("Dropping current conversation table...")
        conn.execute(text("DROP TABLE IF EXISTS conversation CASCADE;"))
        
        # Create the new conversation table with title column
        print("Creating new conversation table with title column...")
        SQLModel.metadata.create_all(bind=engine)
        
        # Insert back the existing conversations with a default title
        for conv in conversations:
            conn.execute(text("""
                INSERT INTO conversation (id, user_id, title, created_at) 
                VALUES (:id, :user_id, :title, :created_at)
            """), {
                'id': conv.id,
                'user_id': conv.user_id,
                'title': f"Conversation {conv.id[:8]}",
                'created_at': conv.created_at
            })
        
        conn.commit()
        print("Successfully recreated conversation table with title column.")

if __name__ == "__main__":
    print("Checking conversation table structure...")
    
    try:
        add_title_column_if_missing()
    except Exception as e:
        print(f"Error adding title column: {e}")
        print("Attempting to recreate the table...")
        try:
            recreate_table_with_title()
        except Exception as e2:
            print(f"Both approaches failed. Error: {e2}")
            print("Please check your database connection and schema.")
            sys.exit(1)
    
    print("Conversation table fix completed successfully!")