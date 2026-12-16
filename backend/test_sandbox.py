
from app.sandbox.providers.docker_provider import DockerProvider


def test_sandbox():
    provider = DockerProvider()
    sandbox_id = "handover-test-001"

    try:
        # 1. Create a sandbox
        container_id = provider.create(sandbox_id)
        container = provider.sandboxes[sandbox_id]

        result = container.exec_run(
            ["sh", "-c", "ls -ld /workspace && touch /workspace/test.txt && ls -l /workspace"]
        )
        print("Workspace inspection:", result.output.decode())
        print("Workspace exit code:", result.exit_code)
        print("Sandbox created:", container_id)

        # 2. Write a Python file
        provider.write_file(
            sandbox_id,
            "src/main.py",
            'print("Hello from HandOver Sandbox!")'
        )
        print("File written successfully.")

        # 3. Read the file
        content = provider.read_file(sandbox_id, "src/main.py")
        print("File content:", content)

        container = provider.sandboxes[sandbox_id]

        inspection = container.exec_run(
            ["sh", "-c", "pwd; ls -la /workspace; ls -la /workspace/src"]
        )

        print("Filesystem inspection:")
        print(inspection.output.decode())

        # 4. Execute the Python file
        result = provider.execute_command(
            sandbox_id,
            "python src/main.py"
        )

        print("Command output:", result["output"])
        print("Exit code:", result["exit_code"])

        # 5. Verify the result
        assert content == 'print("Hello from HandOver Sandbox!")'
        assert result["exit_code"] == 0
        assert "Hello from HandOver Sandbox!" in result["output"]

        print("All sandbox tests passed!")

    finally:
        # Always clean up the container
        provider.terminate(sandbox_id)
        print("Sandbox terminated.")


if __name__ == "__main__":
    test_sandbox()
