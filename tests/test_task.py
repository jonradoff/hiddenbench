"""
Tests for task loading and manipulation.
"""

import json
import tempfile
from pathlib import Path

import pytest

from hiddenbench.task import Task, TaskInfo, load_tasks_from_directory


def test_task_info_creation():
    """Test TaskInfo creation."""
    info = TaskInfo(content="Test fact", is_shared=True)
    assert info.content == "Test fact"
    assert info.is_shared is True


def test_task_info_to_dict():
    """Test TaskInfo serialization."""
    info = TaskInfo(content="Test fact", is_shared=False)
    d = info.to_dict()
    assert d["content"] == "Test fact"
    assert d["is_shared"] is False


def test_task_info_from_dict():
    """Test TaskInfo deserialization."""
    d = {"content": "Test fact", "is_shared": True}
    info = TaskInfo.from_dict(d)
    assert info.content == "Test fact"
    assert info.is_shared is True


def test_task_creation():
    """Test Task creation."""
    task = Task(
        id="test_001",
        name="Test Task",
        description="A test scenario",
        options=["A", "B", "C"],
        correct_answer="B",
        shared_info=[TaskInfo(content="Shared fact", is_shared=True)],
        unshared_info=[
            [TaskInfo(content="Agent 1 fact", is_shared=False)],
            [TaskInfo(content="Agent 2 fact", is_shared=False)],
            [TaskInfo(content="Agent 3 fact", is_shared=False)],
        ],
    )

    assert task.id == "test_001"
    assert task.name == "Test Task"
    assert len(task.options) == 3
    assert task.correct_answer == "B"


def test_task_get_agent_info():
    """Test getting agent-specific information."""
    task = Task(
        id="test_001",
        name="Test Task",
        description="A test scenario",
        options=["A", "B"],
        correct_answer="A",
        shared_info=[TaskInfo(content="Shared", is_shared=True)],
        unshared_info=[
            [TaskInfo(content="Agent 1 only", is_shared=False)],
            [TaskInfo(content="Agent 2 only", is_shared=False)],
        ],
    )

    agent_info = task.get_agent_info(0, shuffle=False)
    assert len(agent_info) == 2  # 1 shared + 1 unshared

    contents = [i.content for i in agent_info]
    assert "Shared" in contents
    assert "Agent 1 only" in contents
    assert "Agent 2 only" not in contents


def test_task_get_full_info():
    """Test getting complete information set."""
    task = Task(
        id="test_001",
        name="Test Task",
        description="A test scenario",
        options=["A", "B"],
        correct_answer="A",
        shared_info=[TaskInfo(content="Shared", is_shared=True)],
        unshared_info=[
            [TaskInfo(content="Agent 1 only", is_shared=False)],
            [TaskInfo(content="Agent 2 only", is_shared=False)],
        ],
    )

    full_info = task.get_full_info(shuffle=False)
    assert len(full_info) == 3  # 1 shared + 2 unshared

    contents = [i.content for i in full_info]
    assert "Shared" in contents
    assert "Agent 1 only" in contents
    assert "Agent 2 only" in contents


def test_task_serialization():
    """Test Task to/from dict."""
    task = Task(
        id="test_001",
        name="Test Task",
        description="A test scenario",
        options=["A", "B"],
        correct_answer="A",
        shared_info=[TaskInfo(content="Shared", is_shared=True)],
        unshared_info=[
            [TaskInfo(content="Agent 1 only", is_shared=False)],
        ],
    )

    d = task.to_dict()
    restored = Task.from_dict(d)

    assert restored.id == task.id
    assert restored.name == task.name
    assert restored.correct_answer == task.correct_answer
    assert len(restored.shared_info) == len(task.shared_info)


def test_task_file_save_load():
    """Test saving and loading task from file."""
    task = Task(
        id="test_001",
        name="Test Task",
        description="A test scenario",
        options=["A", "B"],
        correct_answer="A",
        shared_info=[TaskInfo(content="Shared", is_shared=True)],
        unshared_info=[
            [TaskInfo(content="Agent 1 only", is_shared=False)],
        ],
    )

    with tempfile.TemporaryDirectory() as tmpdir:
        path = Path(tmpdir) / "test_task.json"
        task.save(path)

        assert path.exists()

        loaded = Task.from_file(path)
        assert loaded.id == task.id
        assert loaded.name == task.name


def test_load_tasks_from_directory():
    """Test loading multiple tasks from directory."""
    with tempfile.TemporaryDirectory() as tmpdir:
        # Create two task files
        for i in range(2):
            task = Task(
                id=f"test_{i}",
                name=f"Test Task {i}",
                description="A test scenario",
                options=["A", "B"],
                correct_answer="A",
                shared_info=[TaskInfo(content="Shared", is_shared=True)],
                unshared_info=[
                    [TaskInfo(content="Agent 1 only", is_shared=False)],
                ],
            )
            task.save(Path(tmpdir) / f"task_{i}.json")

        tasks = load_tasks_from_directory(tmpdir)
        assert len(tasks) == 2


def test_load_tasks_empty_directory():
    """Test loading from empty directory."""
    with tempfile.TemporaryDirectory() as tmpdir:
        tasks = load_tasks_from_directory(tmpdir)
        assert len(tasks) == 0


def test_load_tasks_nonexistent_directory():
    """Test loading from non-existent directory."""
    tasks = load_tasks_from_directory("/nonexistent/path")
    assert len(tasks) == 0
