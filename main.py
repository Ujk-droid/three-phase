import sys
import os
from pathlib import Path

# Add project root to sys.path to import ai_agent
project_root = Path(__file__).parent.parent.absolute()
sys.path.insert(0, str(project_root))

from fastapi import FastAPI, Depends, HTTPException, status
from contextlib import asynccontextmanager
from typing import List
from sqlmodel import Session, select, func
from database import create_db_and_tables, get_session
from models import Task, TaskCreate, TaskUpdate, TaskRead, User, UserCreate, UserRead, Token, Conversation, Message
from passlib.context import CryptContext
from datetime import datetime, timedelta
from typing import Optional
import uuid
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials, OAuth2PasswordRequestForm
from jose import JWTError, jwt
from dotenv import load_dotenv
from pydantic import ValidationError
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

# Load environment variables
load_dotenv()

# Password hashing
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

# JWT settings
SECRET_KEY = os.getenv("SECRET_KEY", "your-secret-key-change-in-production")
if not SECRET_KEY or SECRET_KEY == "your-secret-key-change-in-production":
    raise ValueError("SECRET_KEY environment variable must be set to a secure value in production")
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 30

# Security
security = HTTPBearer()

import traceback
from sqlmodel import create_engine
from sqlalchemy import text

# Define lifespan to run database setup on startup
@asynccontextmanager
async def lifespan(app: FastAPI):
    # Run database setup on startup
    create_db_and_tables()

    # Perform forced migration for Neon DB
    try:
        # Get the engine from the database module
        from database import engine
        with engine.connect() as conn:
            # Execute raw SQL to add columns if they don't exist
            conn.execute(text("ALTER TABLE message ADD COLUMN IF NOT EXISTS role VARCHAR(50);"))
            conn.execute(text("ALTER TABLE conversation ADD COLUMN IF NOT EXISTS title VARCHAR(255);"))
            conn.commit()
    except Exception as e:
        print(f"Error during database migration: {str(e)}")
        print(traceback.format_exc())

    yield
    # Any cleanup code can go here if needed


app = FastAPI(lifespan=lifespan, title="TaskFlow API", version="1.0.0")

# Add CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://127.0.0.1:3000", "http://localhost:3001", "http://127.0.0.1:3001", "http://localhost:8000", "https://localhost:3000", "https://127.0.0.1:3000"],  # Allow specific origins including frontend
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    allow_origin_regex=r"https?://(localhost|127\.0\.0\.1):[0-9]+",  # Allow any localhost port
)


@app.get("/")
def read_root():
    return {"message": "TaskFlow API is running!"}


# Helper functions
def verify_password(plain_password: str, hashed_password: str) -> bool:
    return pwd_context.verify(plain_password, hashed_password)


def get_password_hash(password: str) -> str:
    return pwd_context.hash(password)


def create_access_token(data: dict, expires_delta: Optional[timedelta] = None):
    to_encode = data.copy()
    if expires_delta:
        expire = datetime.utcnow() + expires_delta
    else:
        expire = datetime.utcnow() + timedelta(minutes=15)
    to_encode.update({"exp": expire})
    encoded_jwt = jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)
    return encoded_jwt


def get_user_by_username(session: Session, username: str):
    from sqlmodel import select
    try:
        return session.exec(select(User).where(User.username == username)).first()
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Database error: {str(e)}")


def get_user_by_email(session: Session, email: str):
    from sqlmodel import select
    try:
        return session.exec(select(User).where(User.email == email)).first()
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Database error: {str(e)}")


async def get_current_user(credentials: HTTPAuthorizationCredentials = Depends(security), session: Session = Depends(get_session)):
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = jwt.decode(credentials.credentials, SECRET_KEY, algorithms=[ALGORITHM])
        user_id: str = payload.get("sub")
        if user_id is None:
            raise credentials_exception
    except JWTError:
        raise credentials_exception

    user = session.get(User, user_id)
    if user is None:
        raise credentials_exception
    return user


# Authentication endpoints
@app.post("/auth/signup", response_model=UserRead)
def signup(user_create: UserCreate, session: Session = Depends(get_session)):
    try:
        # Check if user already exists
        existing_user = get_user_by_username(session, user_create.username)
        if existing_user:
            raise HTTPException(status_code=400, detail="Username already registered")

        existing_email = get_user_by_email(session, user_create.email)
        if existing_email:
            raise HTTPException(status_code=400, detail="Email already registered")

        # Hash the password
        hashed_password = get_password_hash(user_create.password)

        # Create new user
        db_user = User(
            id=str(uuid.uuid4()),
            username=user_create.username,
            email=user_create.email,
            hashed_password=hashed_password,
            is_admin=False,  # Default to False for new signups
            is_user=True     # Default to True for regular users
        )
        session.add(db_user)
        session.commit()
        session.refresh(db_user)
        return db_user
    except ValidationError as ve:
        raise HTTPException(status_code=422, detail=f"Validation error: {ve.errors()}")
    except HTTPException:
        raise
    except Exception as e:
        session.rollback()
        raise HTTPException(status_code=500, detail=f"An error occurred during signup: {str(e)}")


@app.post("/auth/login")
def login(form_data: OAuth2PasswordRequestForm = Depends(), session: Session = Depends(get_session)):
    try:
        username = form_data.username  # This will be the email
        password = form_data.password
        from sqlmodel import select
        # Look for user by email instead of username
        user = session.exec(select(User).where(User.email == username)).first()
        if not user or not verify_password(password, user.hashed_password):
            raise HTTPException(status_code=400, detail="Incorrect email or password")

        access_token_expires = timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
        access_token = create_access_token(
            data={"sub": user.id}, expires_delta=access_token_expires
        )

        return {
            "access_token": access_token,
            "token_type": "bearer",
            "user_id": user.id,
            "is_admin": user.is_admin,
            "is_user": user.is_user
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"An error occurred during login: {str(e)}")




# Simplified endpoints that extract user_id from JWT token
@app.post("/tasks", response_model=TaskRead, status_code=status.HTTP_201_CREATED)
def create_task(task: TaskCreate, current_user: User = Depends(get_current_user), session: Session = Depends(get_session)):
    """
    Create a new task for the authenticated user
    """
    try:
        db_task = Task(user_id=current_user.id, **task.model_dump())
        session.add(db_task)
        session.commit()
        session.refresh(db_task)
        return db_task
    except HTTPException:
        raise
    except Exception as e:
        session.rollback()
        raise HTTPException(status_code=500, detail=f"An error occurred while creating the task: {str(e)}")


@app.get("/tasks", response_model=List[TaskRead])
def read_tasks(current_user: User = Depends(get_current_user), session: Session = Depends(get_session)):
    """
    Get all tasks for the authenticated user
    """
    try:
        from sqlmodel import select
        tasks = session.exec(select(Task).where(Task.user_id == current_user.id)).all()
        return tasks
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"An error occurred while retrieving tasks: {str(e)}")


@app.get("/tasks/{task_id}", response_model=TaskRead)
def read_task(task_id: str, current_user: User = Depends(get_current_user), session: Session = Depends(get_session)):
    """
    Get a specific task by ID for the authenticated user
    """
    try:
        task = session.get(Task, task_id)
        if not task or task.user_id != current_user.id:
            raise HTTPException(status_code=404, detail="Task not found")
        return task
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"An error occurred while retrieving the task: {str(e)}")


@app.put("/tasks/{task_id}", response_model=TaskRead)
def update_task(task_id: str, task_update: TaskUpdate, current_user: User = Depends(get_current_user), session: Session = Depends(get_session)):
    """
    Update a specific task by ID for the authenticated user
    """
    try:
        task = session.get(Task, task_id)
        if not task or task.user_id != current_user.id:
            raise HTTPException(status_code=404, detail="Task not found")

        # Update task fields
        for field, value in task_update.model_dump(exclude_unset=True).items():
            setattr(task, field, value)

        # If status is being updated to 'completed', set completed_at timestamp
        if hasattr(task_update, 'status') and task_update.status == "completed" and task.status != "completed":
            task.completed_at = datetime.utcnow()
        # If status is being updated from 'completed' to something else, clear completed_at
        elif hasattr(task_update, 'status') and task_update.status != "completed" and task.status == "completed":
            task.completed_at = None

        session.add(task)
        session.commit()
        session.refresh(task)
        return task
    except HTTPException:
        raise
    except Exception as e:
        session.rollback()
        raise HTTPException(status_code=500, detail=f"An error occurred while updating the task: {str(e)}")


@app.delete("/tasks/{task_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_task(task_id: str, current_user: User = Depends(get_current_user), session: Session = Depends(get_session)):
    """
    Delete a specific task by ID for the authenticated user
    """
    try:
        task = session.get(Task, task_id)
        if not task or task.user_id != current_user.id:
            raise HTTPException(status_code=404, detail="Task not found")

        session.delete(task)
        session.commit()
        return
    except HTTPException:
        raise
    except Exception as e:
        session.rollback()
        raise HTTPException(status_code=500, detail=f"An error occurred while deleting the task: {str(e)}")


# Admin stats endpoint
@app.get("/api/admin/stats")
def get_admin_stats(current_user: User = Depends(get_current_user), session: Session = Depends(get_session)):
    """
    Get admin statistics - only accessible if current_user.is_admin == True
    """
    if not current_user.is_admin:
        raise HTTPException(status_code=403, detail="Only admin users can access this endpoint")

    from sqlmodel import select
    from datetime import datetime, timedelta

    # Total Users count
    total_users = session.exec(select(func.count(User.id))).one()

    # Total Tasks count
    total_tasks = session.exec(select(func.count(Task.id))).one()

    # Tasks distribution by Priority (Low, Medium, High)
    priority_counts = {}
    for priority in ["low", "medium", "high"]:
        count = session.exec(select(func.count(Task.id)).where(Task.priority == priority)).one()
        priority_counts[priority] = count

    # Tasks distribution by Status (Pending, Completed)
    status_counts = {}
    for status in ["pending", "completed"]:
        count = session.exec(select(func.count(Task.id)).where(Task.status == status)).one()
        status_counts[status] = count

    # Recent Task activity (tasks created in the last 7 days) for a Line Chart
    seven_days_ago = datetime.utcnow() - timedelta(days=7)
    recent_tasks = session.exec(
        select(Task).where(Task.created_at >= seven_days_ago)
    ).all()

    # Group by date for the line chart
    from collections import defaultdict
    daily_task_counts = defaultdict(int)
    for task in recent_tasks:
        date_str = task.created_at.strftime("%Y-%m-%d")
        daily_task_counts[date_str] += 1

    # Format for chart (sort by date)
    recent_task_activity = []
    for date_str in sorted(daily_task_counts.keys()):
        recent_task_activity.append({
            "date": date_str,
            "count": daily_task_counts[date_str]
        })

    return {
        "total_users": total_users,
        "total_tasks": total_tasks,
        "tasks_by_priority": priority_counts,
        "tasks_by_status": status_counts,
        "recent_task_activity": recent_task_activity
    }


# Chat endpoint
class ChatRequest(BaseModel):
    message: str
    conversation_id: Optional[str] = None


class ChatResponse(BaseModel):
    response: str
    conversation_id: str
    actions: Optional[list] = []  # Track actions performed by the agent


@app.post("/api/{user_id}/chat", response_model=ChatResponse)
async def chat(user_id: str, request: ChatRequest, credentials: HTTPAuthorizationCredentials = Depends(security), session: Session = Depends(get_session)):
    """
    Chat endpoint that connects with the AI agent and MCP server
    """
    try:
        # Verify user exists
        user = session.get(User, user_id)
        if not user:
            raise HTTPException(status_code=404, detail="User not found")

        # Find or create conversation
        conversation = None
        if request.conversation_id:
            conversation = session.get(Conversation, request.conversation_id)
            if not conversation or conversation.user_id != user_id:
                raise HTTPException(status_code=404, detail="Conversation not found")
        else:
            # Find the most recent conversation for this user or create a new one
            conversation_query = select(Conversation).where(Conversation.user_id == user_id).order_by(Conversation.created_at.desc()).limit(1)
            conversation = session.exec(conversation_query).first()

            if not conversation:
                # Create a new conversation with a title from the first 50 characters of the message
                title = request.message[:50] if request.message else "New Conversation"
                conversation = Conversation(user_id=user_id, title=title)
                session.add(conversation)
                session.commit()
                session.refresh(conversation)

        # Fetch the last 10 messages from the conversation for context
        messages_query = select(Message).where(Message.conversation_id == conversation.id).order_by(Message.created_at.desc()).limit(10)
        recent_messages = session.exec(messages_query).all()
        recent_messages.reverse()  # Reverse to get chronological order

        # Create the full message with context
        context = "\n".join([f"{msg.role}: {msg.content}" for msg in recent_messages])
        full_message = f"Context:\n{context}\n\nUser message: {request.message}"

        # Initialize the agent
        from ai_agent.agent import create_todo_agent, chat_with_agent
        agent = create_todo_agent()

        # Prepare the message with session token (using the actual JWT token from credentials)
        agent_message = f"User session token: {credentials.credentials}\n\n{full_message}"

        # Execute the agent with user_id and session for direct database access
        agent_response = await chat_with_agent(agent_message, agent, user_id, session)

        # Extract actions from the agent response based on keywords
        actions = []
        if "I have created the task:" in agent_response:
            # Extract task title from response
            start_idx = agent_response.find("I have created the task:") + len("I have created the task:")
            task_title = agent_response[start_idx:].split("\n")[0].strip()
            actions.append({
                "action": "create_task",
                "task_title": task_title
            })
        elif "I have deleted the task:" in agent_response:
            # Extract task title from response
            start_idx = agent_response.find("I have deleted the task:") + len("I have deleted the task:")
            task_title = agent_response[start_idx:].split("\n")[0].strip()
            actions.append({
                "action": "delete_task",
                "task_title": task_title
            })
        elif "I have updated the task:" in agent_response:
            # Extract task title from response
            start_idx = agent_response.find("I have updated the task:") + len("I have updated the task:")
            task_title = agent_response[start_idx:].split("\n")[0].strip()
            actions.append({
                "action": "update_task",
                "task_title": task_title
            })
        elif "Database connection timeout" in agent_response:
            actions.append({
                "action": "error",
                "error_type": "timeout",
                "message": "Database connection timeout"
            })
        elif "Session expired or invalid" in agent_response:
            actions.append({
                "action": "error",
                "error_type": "session_expired",
                "message": "Session expired or invalid"
            })
        elif "Task not found" in agent_response:
            actions.append({
                "action": "error",
                "error_type": "task_not_found",
                "message": "Task not found"
            })
        elif "I encountered an error:" in agent_response:
            actions.append({
                "action": "error",
                "error_type": "generic_error",
                "message": agent_response
            })

        # Save user message to database
        user_message = Message(
            conversation_id=conversation.id,
            role="user",
            content=request.message
        )
        session.add(user_message)

        # Save assistant response to database
        assistant_message = Message(
            conversation_id=conversation.id,
            role="assistant",
            content=agent_response
        )
        session.add(assistant_message)

        session.commit()

        return ChatResponse(
            response=agent_response,
            conversation_id=conversation.id,
            actions=actions
        )
    except Exception as e:
        session.rollback()
        # Print detailed traceback for debugging
        import traceback
        print("ERROR in chat endpoint:")
        print(traceback.format_exc())

        # Provide more specific error details for debugging
        error_detail = str(e)
        if "timeout" in error_detail.lower():
            raise HTTPException(status_code=500, detail=f"Database connection timeout: {error_detail}")
        elif "invalid" in error_detail.lower() or "expired" in error_detail.lower():
            raise HTTPException(status_code=401, detail=f"Session expired or invalid: {error_detail}")
        elif "not found" in error_detail.lower():
            raise HTTPException(status_code=404, detail=f"Resource not found: {error_detail}")
        else:
            raise HTTPException(status_code=500, detail=f"Error processing chat: {error_detail}")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
