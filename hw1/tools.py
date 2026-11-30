from langchain_core.tools import tool
from pydantic import BaseModel, Field, field_validator
from typing import Literal
from enum import Enum
import json
import uuid
import os
from dotenv import load_dotenv
from datetime import datetime, timezone, timedelta

load_dotenv()

# CRUD TOOLS (tasks.json):

# ADD_TASK TOOL

class Urgency_level(str, Enum):
    LOW = "Low"
    MEDIUM = "Medium"
    HIGH = "High"

class status_state(str, Enum):

    PENDING = "Pending"
    FINISHED = "Finished"

class Create_Task_Input(BaseModel):

    Task: str = Field(
        description="Текстове представлення завдання"
    )

    Urgency: Urgency_level = Field(
        description="Рівень терміновості завдання, може приймати значення: Low, Medium, High.",
        default=Urgency_level.LOW
    )

    Deadline: int|None = Field(
        description="Число хвилин до дедлайну зі створення задачі.",
        default=None
    )

    @field_validator("Task")
    @classmethod
    def Task_check(cls, x:str) -> str:
        if len(x.strip()) <= 1:
            raise ValueError("Завдання повинно мати хоча б одне слово.")
        return x

    @field_validator("Deadline")
    @classmethod
    def validate_deadline(cls, value):
        if value is not None and value <= 0:
            raise ValueError("Дедлайн не може бути відємним чи рівним нулю.")
        return value

@tool(args_schema=Create_Task_Input)
def add_task(Task:str, Urgency: Urgency_level, Deadline:int|None=None):

    """
    Додає завдання до бази завдань.
    """

    task_id = str(uuid.uuid4())[:8]

    new_task = {
    "task": Task,
    "urgency": Urgency.value,
    "deadline": Deadline,

    "task_id": task_id,
    "status": status_state.PENDING,
    "created_at": datetime.now(timezone.utc).isoformat()
    }

    path = os.getenv("PATH_TO_TASKSJSON")

    if not path:
        return json.dumps({
            "success": False,
            "error": "json файл не конфігурован."
        }, ensure_ascii=False)

    try:
        if os.path.exists(path=path):
            with open(path, mode='r', encoding='utf-8') as file:
                tasks = json.load(file)

        else:
            tasks = []

        tasks.append(new_task)

        with open(path, mode='w+', encoding="utf-8") as file:
            json.dump(
                tasks,
                file,
                ensure_ascii=False,
                indent=4
            )

        return json.dumps({
            "success": True,
            "message": "Інструмент успішно виконався.",
            "task": new_task
        }, ensure_ascii=False)

    except (OSError, json.JSONDecodeError, ValueError) as e:
        return json.dumps({
            "success": False,
            "error": str(e)
        }, ensure_ascii=False)


# GET_ALL_TASKS TOOL

class Deadline_cls(str, Enum):
    MISSED = "missed"
    ONGOING = "ongoing"
    NONE = "none"
class Get_all_tasks_input(BaseModel):

    urgency_filter: Urgency_level|None = Field(
        description="Фільтр по терміновості, може приймати значення: Low, Medium, High. Якщо не задан то приймає значення None.",
        default=None
    )

    time_filter: int|None = Field(
        description="Фільтр по часу, Приймає числові значення в хвилинах та повертає релевантні записи.",
        default=None
    )

    deadline_filter: Deadline_cls|None = Field(
        description="Фільтр по тому пройшов дедлайн чи ні, приймає значення: 'missed' = дата дедлайну вже пропущена," \
        " 'ongoing' = до дедлайна ще є час, 'none' = дедлайна не повинно бути.",
        default=None
    )

    @field_validator("time_filter")
    @classmethod
    def validate_time_filter(cls, x):
        if x is not None and x <= 0:
            raise ValueError("Time_filter повинен бути позитивним цілочисленим числом.")
        return x

@tool(args_schema=Get_all_tasks_input)
def get_all_tasks(
    urgency_filter:Urgency_level|None = None,
    time_filter:int|None = None,
    deadline_filter:Deadline_cls|None = None
):

    """
    Віддає список всіх збережених завдань.
    """

    path = os.getenv("PATH_TO_TASKSJSON")
    
    if not path:
        return json.dumps({
            "success": False,
            "error": "json file не конфігурованний."
        }, ensure_ascii=False)

    try:
        if not os.path.exists(path):
            tasks = []
        else:
            with open(path, "r", encoding="utf-8") as file:
                tasks = json.load(file)

        if not isinstance(tasks, list):
            raise ValueError("Tasks JSON must contain a list.")

        result = []

        now = datetime.now(timezone.utc)

        for task in tasks:

            # Urgency filter
            if urgency_filter is not None:
                if task.get("urgency") != urgency_filter.value:
                    continue

            # Time filter
            if time_filter is not None:
                created_at = datetime.fromisoformat(task["created_at"])

                # Defensive handling of timestamps without timezone
                if created_at.tzinfo is None:
                    created_at = created_at.replace(tzinfo=timezone.utc)

                time_difference = now - created_at

                if time_difference < timedelta(0):
                    continue

                if time_difference > timedelta(minutes=time_filter):
                    continue

            # Deadline filter
            if deadline_filter is not None:
                created_at = datetime.fromisoformat(task["created_at"])

                if created_at.tzinfo is None:
                    created_at = created_at.replace(tzinfo=timezone.utc)

                if task['deadline'] is not None:
                    deadline = created_at + timedelta(minutes=task["deadline"])
                    missed_deadline = deadline < now
                    if missed_deadline:
                        missed_deadline = 'missed'
                    else:
                        missed_deadline = 'ongoing'

                    if deadline_filter.value != missed_deadline:
                        continue
                elif task['deadline'] is None and deadline_filter != Deadline_cls.NONE:
                    continue

            result.append(task)

        return json.dumps({
            "success": True,
            "count": len(result),
            "tasks": result
        }, ensure_ascii=False)

    except (OSError, json.JSONDecodeError, ValueError, KeyError, TypeError) as e:
        return json.dumps({
            "success": False,
            "error": str(e)
        }, ensure_ascii=False)


# DELETE TASK BY ID TOOL

class Delete_task_by_id_input(BaseModel):

    id : str = Field(
        description="ІД задачі яку треба видалити."
    )

    @field_validator("id")
    @classmethod
    def validate_id(cls, value):
        if len(value) != 8:
            raise ValueError("id має бути довжиною рівно в 8 символів.")
        return value

@tool(args_schema=Delete_task_by_id_input)
def delete_task_by_id(id:str):
        """
        Видаляє завдання за його ІД.
        """

        path = os.getenv("PATH_TO_TASKSJSON")
        
        if not path:
            return json.dumps({
                "success": False,
                "error": "json file не конфігурованний."
            }, ensure_ascii=False)
    
        try:
            # load json
            if not os.path.exists(path):
                tasks = []
            else:
                with open(path, "r", encoding="utf-8") as file:
                    tasks = json.load(file)
    
            if not isinstance(tasks, list):
                raise ValueError("Tasks JSON must contain a list.")

            # find task to delete
    
            task_to_delete = next(
            (task for task in tasks if task.get("task_id") == id),
            None
            )

            if task_to_delete is None:
                return json.dumps({
                    "success": False,
                    "error": f"Задача з id:{id} не була знайдена."
                }, ensure_ascii=False)

            # deleting task

            tasks.remove(task_to_delete)

            # saving changes
            with open(path, mode='w', encoding='utf-8') as file:
                json.dump(
                    tasks,
                    file,
                    ensure_ascii=False,
                    indent=4
                )
    
            return json.dumps({
                "success": True,
                "message": f"Задача id:{id} була видалена.",
                "tasks": task_to_delete
            }, ensure_ascii=False)
    
        except (OSError, json.JSONDecodeError, ValueError, KeyError, TypeError) as e:
            return json.dumps({
                "success": False,
                "error": str(e)
            }, ensure_ascii=False)


# UPDATE TASK BY ID TOOL

class Update_task_input(BaseModel):

    id: str = Field(
        description="ID задачі, яку потрібно змінити."
    )

    task_changed: str | None = Field(
        default=None,
        description="Новий текст завдання."
    )

    urgency_changed: Urgency_level | None = Field(
        default=None,
        description="Новий рівень терміновості."
    )

    deadline_changed: int | None = Field(
        default=None,
        description="Новий дедлайн у хвилинах."
    )

    clear_deadline: bool = Field(
        default=False,
        description="True, якщо потрібно видалити існуючий дедлайн."
    )

    status_changed: status_state | None = Field(
        default=None,
        description="Новий статус завдання."
    )

    @field_validator("task_changed")
    @classmethod
    def validate_task(cls, value):
        if value is not None:
            value = value.strip()
            if len(value) <= 1:
                raise ValueError("Task повинен містити мінімум 2 літери.")
        return value

    @field_validator("deadline_changed")
    @classmethod
    def validate_deadline(cls, value):
        if value is not None and value <= 0:
            raise ValueError("Deadline повинен бути позитивним числом.")
        return value
    
@tool(args_schema=Update_task_input)
def update_task_by_id(
    id, task_changed, urgency_changed, deadline_changed, status_changed, clear_deadline
):
    """
    Оновлює запис завдання за його ІД.
    """

    path = os.getenv("PATH_TO_TASKSJSON")

    if not path:
                return json.dumps({
                    "success": False,
                    "error": "json file не конфігурованний."
                }, ensure_ascii=False)

    try:
        # load json
        if not os.path.exists(path=path):
            tasks = []

        else:
            with open(path, 'r', encoding="utf-8") as file:
                tasks = json.load(file)
                if not tasks:
                    tasks = []
        if not isinstance(tasks, list):
                        raise ValueError("Tasks JSON must contain a list.")


        task_to_update = next(
            (task for task in tasks if task.get("task_id") == id), None
        )
        if task_to_update is None:
            return json.dumps({
                "success": False,
                "error": f"Задача з id:{id} не була знайдена."
            }, ensure_ascii=False)

        task_to_update['status'] = status_changed.value
        if task_changed != None:
            task_to_update['task'] = task_changed
        if urgency_changed != None:
            task_to_update['urgency'] = urgency_changed.value
        if deadline_changed != None:
            task_to_update['deadline'] = deadline_changed
        if clear_deadline != None:
            task_to_update['deadline'] = None

        with open(path, 'w', encoding='utf-8') as file:
            json.dump(tasks, file, ensure_ascii=False, indent=4)

        return json.dumps({
            "success": True,
            "message": f"Задача id:{id} була оновленна.",
            "tasks": task_to_update
        }, ensure_ascii=False)
    except (OSError, json.JSONDecodeError, ValueError, KeyError, TypeError) as e:
                return json.dumps({
                    "success": False,
                    "error": str(e)
                }, ensure_ascii=False)