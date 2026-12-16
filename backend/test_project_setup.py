
from app.sandbox.project_setup import get_install_command


def test_node_install():
    info = {"type": "node"}

    command = get_install_command(info)

    assert command is not None
    assert "npm install" in command


def test_python_requirements():
    info = {
        "type": "python",
        "framework": "python",
    }

    command = get_install_command(info)

    assert ".venv" in command
    assert "requirements.txt" in command


def test_django_install():
    info = {
        "type": "python",
        "framework": "django",
    }

    command = get_install_command(info)

    assert "requirements.txt" in command
    assert ".venv" in command


def test_unknown_project():
    info = {"type": "unknown"}

    assert get_install_command(info) is None


if __name__ == "__main__":
    test_node_install()
    test_python_requirements()
    test_django_install()
    test_unknown_project()

    print("ALL PROJECT SETUP TESTS PASSED!")
