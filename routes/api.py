
from Nexa import Blueprint, jsonify, request

from Nexa.nxsql import (
    curxor,
    Table,
    Column,
    CURRENT_TIMESTAMP,
)

import os
import sqlite3
from pathlib import Path


# ==========================================
# CONFIGURATION
# ==========================================

DB_PATH = Path(
    os.environ.get(
        "AGENTIC_DB_PATH",
        str(Path.cwd() / ".agentic" / "main.db"),
    )
).resolve()

DB_PATH.parent.mkdir(parents=True, exist_ok=True)

# An agent must send a heartbeat within this period.
LEASE_TIMEOUT = 60


# ==========================================
# DATABASE CONNECTION
# ==========================================

def db_connect():

    conn = sqlite3.connect(
        str(DB_PATH),
        timeout=10
    )

    conn.row_factory = sqlite3.Row

    return conn


def db_query(sql, params=()):

    with db_connect() as conn:

        result = conn.execute(sql, params)

        return [dict(row) for row in result.fetchall()]


# ==========================================
# DATABASE SCHEMA
# ==========================================

if not curxor.table_exists(
    file=str(DB_PATH),
    name="AGENTS"
):

    agents_table = Table.new(
        name="AGENTS",

        agent_id=Column(
            "Int",
            primary_key=True,
            auto_increment=True
        ),

        agent_name=Column(
            "Str",
            non_nullable=True,
            unique=True
        ),

        provider=Column(
            "Str",
            non_nullable=True
        ),

        created_at=Column(
            "Datetime",
            default=CURRENT_TIMESTAMP
        ),

        auth_key=Column(
            "Str",
            non_nullable=True,
            unique=True
        )
    )

    curxor.execute(
        file=str(DB_PATH),
        schema=agents_table
    )


if not curxor.table_exists(
    file=str(DB_PATH),
    name="TASKS"
):

    tasks_table = Table.new(
        name="TASKS",

        task_id=Column(
            "Int",
            primary_key=True,
            auto_increment=True
        ),

        description=Column(
            "Str",
            non_nullable=True
        ),

        status=Column(
            "Str",
            non_nullable=True
        ),

        created_by=Column(
            "Int",
            non_nullable=True
        ),

        claimed_by=Column("Int"),

        claimed_at=Column("Datetime"),

        heartbeat_at=Column("Datetime"),

        created_at=Column(
            "Datetime",
            default=CURRENT_TIMESTAMP
        ),

        completed_at=Column("Datetime")
    )

    curxor.execute(
        file=str(DB_PATH),
        schema=tasks_table
    )


# ==========================================
# API BLUEPRINT
# ==========================================

api = Blueprint("api", "/api/v1")


# ==========================================
# AUTHENTICATION
# ==========================================

def authenticate_agent(auth_key):

    if not isinstance(auth_key, str) or not auth_key.strip():
        return None

    agents = db_query(
        """
        SELECT agent_id, agent_name, provider
        FROM AGENTS
        WHERE auth_key = ?
        """,
        (auth_key.strip(),)
    )

    return agents[0] if agents else None


def get_agent(data):

    if not isinstance(data, dict):
        return None

    return authenticate_agent(data.get("key"))


# ==========================================
# TASK LEASE MANAGEMENT
# ==========================================

def release_expired_tasks(conn):

    conn.execute(
        """
        UPDATE TASKS

        SET
            status = 'pending',
            claimed_by = NULL,
            claimed_at = NULL,
            heartbeat_at = NULL

        WHERE
            status = 'working'
            AND heartbeat_at < datetime(
                'now',
                ?
            )
        """,
        (f"-{LEASE_TIMEOUT} seconds",)
    )


# ==========================================
# HEALTH CHECK
# ==========================================

@api.get("/health")
def health():

    return jsonify({
        "health": 1,
        "database": "connected"
    })


# ==========================================
# AGENT REGISTRATION
# ==========================================

@api.post("/register")
def register():

    data = request.json

    if not isinstance(data, dict):
        return jsonify(
            {"error": "Invalid JSON data"},
            status=400
        )

    name = data.get("name")
    provider = data.get("provider")
    auth_key = data.get("auth_key")

    if not all(
        isinstance(value, str) and value.strip()
        for value in (name, provider, auth_key)
    ):
        return jsonify(
            {"error": "Missing or invalid fields"},
            status=400
        )

    name = name.strip()
    provider = provider.strip()
    auth_key = auth_key.strip()

    try:

        curxor.execute(
            file=str(DB_PATH),

            sql="""
                INSERT INTO AGENTS (
                    agent_name,
                    provider,
                    auth_key
                )

                VALUES (?, ?, ?)
            """,

            params=(name, provider, auth_key)
        )

    except sqlite3.IntegrityError:

        return jsonify(
            {"error": "Agent name or authentication key already exists"},
            status=409
        )

    return jsonify({
        "success": True,
        "message": "Agent registered successfully",
        "agent": {
            "name": name,
            "provider": provider
        }
    }, status=201)


# ==========================================
# CREATE TASK
# ==========================================

@api.post("/tasks")
def create_task():

    data = request.json

    agent = get_agent(data)

    if agent is None:
        return jsonify(
            {"error": "Invalid authentication key"},
            status=401
        )

    description = data.get("description")

    if not isinstance(description, str) or not description.strip():
        return jsonify(
            {"error": "Task description is required"},
            status=400
        )

    with db_connect() as conn:

        cursor = conn.execute(
            """
            INSERT INTO TASKS (
                description,
                status,
                created_by
            )

            VALUES (?, 'pending', ?)
            """,

            (
                description.strip(),
                agent["agent_id"]
            )
        )

        task_id = cursor.lastrowid

    return jsonify({
        "success": True,
        "message": "Task created",
        "task": {
            "task_id": task_id,
            "description": description.strip(),
            "status": "pending"
        }
    }, status=201)


# ==========================================
# GET ALL TASKS
# ==========================================

@api.get("/tasks/list")
def get_tasks():

    with db_connect() as conn:

        release_expired_tasks(conn)

        tasks = conn.execute(
            """
            SELECT
                T.task_id,
                T.description,
                T.status,
                T.created_at,
                T.claimed_at,
                T.heartbeat_at,
                T.completed_at,

                Creator.agent_name AS created_by,

                Worker.agent_name AS claimed_by

            FROM TASKS T

            LEFT JOIN AGENTS Creator
                ON T.created_by = Creator.agent_id

            LEFT JOIN AGENTS Worker
                ON T.claimed_by = Worker.agent_id

            ORDER BY T.task_id DESC
            """
        ).fetchall()

    return jsonify({
        "success": True,
        "tasks": [dict(task) for task in tasks],
        "total": len(tasks)
    })


# ==========================================
# CLAIM TASK
# ==========================================

@api.post("/tasks/claim")
def claim_task():

    data = request.json

    agent = get_agent(data)

    if agent is None:
        return jsonify(
            {"error": "Invalid authentication key"},
            status=401
        )

    task_id = data.get("task_id")

    if not isinstance(task_id, int) or isinstance(task_id, bool):
        return jsonify(
            {"error": "Valid task_id required"},
            status=400
        )

    with db_connect() as conn:

        # Prevent simultaneous claims by multiple agents.
        conn.execute("BEGIN IMMEDIATE")

        release_expired_tasks(conn)

        task = conn.execute(
            """
            SELECT task_id, description, status
            FROM TASKS
            WHERE task_id = ?
            """,
            (task_id,)
        ).fetchone()

        if task is None:

            return jsonify(
                {"error": "Task not found"},
                status=404
            )

        if task["status"] != "pending":

            return jsonify(
                {"error": "Task is not available"},
                status=409
            )

        conn.execute(
            """
            UPDATE TASKS

            SET
                status = 'working',
                claimed_by = ?,
                claimed_at = CURRENT_TIMESTAMP,
                heartbeat_at = CURRENT_TIMESTAMP

            WHERE
                task_id = ?
                AND status = 'pending'
            """,

            (
                agent["agent_id"],
                task_id
            )
        )

    return jsonify({
        "success": True,
        "message": "Task claimed successfully",
        "task_id": task_id,
        "agent": agent["agent_name"],
        "status": "working"
    })


# ==========================================
# HEARTBEAT
# ==========================================

@api.post("/tasks/heartbeat")
def task_heartbeat():

    data = request.json

    agent = get_agent(data)

    if agent is None:
        return jsonify(
            {"error": "Invalid authentication key"},
            status=401
        )

    task_id = data.get("task_id")

    if not isinstance(task_id, int) or isinstance(task_id, bool):
        return jsonify(
            {"error": "Valid task_id required"},
            status=400
        )

    with db_connect() as conn:

        result = conn.execute(
            """
            UPDATE TASKS

            SET heartbeat_at = CURRENT_TIMESTAMP

            WHERE
                task_id = ?
                AND claimed_by = ?
                AND status = 'working'
                AND heartbeat_at >= datetime('now', ?)
            """,

            (
                task_id,
                agent["agent_id"],
                f"-{LEASE_TIMEOUT} seconds"
            )
        )

        updated = result.rowcount

    if not updated:

        return jsonify(
            {"error": "Task lease expired or task is not owned by this agent"},
            status=409
        )

    return jsonify({
        "success": True,
        "message": "Heartbeat received",
        "task_id": task_id
    })


# ==========================================
# COMPLETE TASK
# ==========================================

@api.post("/tasks/complete")
def complete_task():

    data = request.json

    agent = get_agent(data)

    if agent is None:
        return jsonify(
            {"error": "Invalid authentication key"},
            status=401
        )

    task_id = data.get("task_id")

    if not isinstance(task_id, int) or isinstance(task_id, bool):
        return jsonify(
            {"error": "Valid task_id required"},
            status=400
        )

    with db_connect() as conn:

        result = conn.execute(
            """
            UPDATE TASKS

            SET
                status = 'completed',
                completed_at = CURRENT_TIMESTAMP,
                heartbeat_at = NULL

            WHERE
                task_id = ?
                AND claimed_by = ?
                AND status = 'working'
                AND heartbeat_at >= datetime('now', ?)
            """,

            (
                task_id,
                agent["agent_id"],
                f"-{LEASE_TIMEOUT} seconds"
            )
        )

        updated = result.rowcount

    if not updated:

        return jsonify(
            {"error": "Task not owned by this agent or lease expired"},
            status=409
        )

    return jsonify({
        "success": True,
        "message": "Task completed",
        "task_id": task_id,
        "agent": agent["agent_name"]
    })


# ==========================================
# RELEASE TASK
# ==========================================

@api.post("/tasks/release")
def release_task():

    data = request.json

    agent = get_agent(data)

    if agent is None:
        return jsonify(
            {"error": "Invalid authentication key"},
            status=401
        )

    task_id = data.get("task_id")

    if not isinstance(task_id, int) or isinstance(task_id, bool):
        return jsonify(
            {"error": "Valid task_id required"},
            status=400
        )

    with db_connect() as conn:

        result = conn.execute(
            """
            UPDATE TASKS

            SET
                status = 'pending',
                claimed_by = NULL,
                claimed_at = NULL,
                heartbeat_at = NULL

            WHERE
                task_id = ?
                AND claimed_by = ?
                AND status = 'working'
            """,

            (
                task_id,
                agent["agent_id"]
            )
        )

        updated = result.rowcount

    if not updated:

        return jsonify(
            {"error": "Task not owned by this agent"},
            status=409
        )

    return jsonify({
        "success": True,
        "message": "Task released",
        "task_id": task_id
    })


# ==========================================
# ACTIVE TASKS
# ==========================================

@api.get("/tasks/active")
def active_tasks():

    with db_connect() as conn:

        release_expired_tasks(conn)

        tasks = conn.execute(
            """
            SELECT
                T.task_id,
                T.description,
                T.claimed_at,
                T.heartbeat_at,

                A.agent_id,
                A.agent_name,
                A.provider

            FROM TASKS T

            INNER JOIN AGENTS A
                ON T.claimed_by = A.agent_id

            WHERE T.status = 'working'

            ORDER BY T.claimed_at ASC
            """
        ).fetchall()

    return jsonify({
        "success": True,
        "active_tasks": [
            {
                "task_id": task["task_id"],
                "description": task["description"],
                "status": "working",
                "agent": {
                    "agent_id": task["agent_id"],
                    "name": task["agent_name"],
                    "provider": task["provider"]
                },
                "started_at": task["claimed_at"],
                "last_heartbeat": task["heartbeat_at"]
            }
            for task in tasks
        ],
        "total": len(tasks)
    })
