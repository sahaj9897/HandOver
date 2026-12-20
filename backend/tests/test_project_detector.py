
from app.sandbox.project_detector import (
    detect_project,
    detect_node_start_command,
)


def test_react_detection():
    result = detect_project([
        "package.json",
        "vite.config.js",
        "src/App.jsx",
    ])

    assert result["type"] == "node"
    assert result["framework"] == "react"


def test_django_detection():
    result = detect_project([
        "manage.py",
        "requirements.txt",
    ])

    assert result["framework"] == "django"


def test_python_detection():
    result = detect_project([
        "main.py",
        "requirements.txt",
    ])

    assert result["type"] == "python"


def test_unknown_detection():
    result = detect_project([
        "README.md",
    ])

    assert result["type"] == "unknown"


def test_npm_dev_script():
    package_json = """
    {
        "scripts": {
            "dev": "vite",
            "build": "vite build"
        }
    }
    """

    command = detect_node_start_command(package_json)

    assert command == "npm run dev -- --host 0.0.0.0"


if __name__ == "__main__":
    test_react_detection()
    test_django_detection()
    test_python_detection()
    test_unknown_detection()
    test_npm_dev_script()

    print("ALL PROJECT DETECTOR TESTS PASSED!")
