
import uuid

from app.sandbox.providers.docker_provider import DockerProvider


def test_persistent_shells():

    provider = DockerProvider()
    sandbox_id = f"handover-test-{uuid.uuid4().hex[:8]}"

    shell1 = None
    shell2 = None

    try:
        # 1. Create one Docker container.
        container_id = provider.create(sandbox_id)
        print("Sandbox created:", container_id)

        # 2. Start two persistent shells.
        shell1 = provider.start_shell(sandbox_id)
        shell2 = provider.start_shell(sandbox_id)

        print("Shell 1:", shell1)
        print("Shell 2:", shell2)

        assert len(provider.list_shells(sandbox_id)) == 2

        # 3. Set environment variable and change directory in shell 1.
        result = provider.send_to_shell(
            sandbox_id,
            shell1,
            "export HANDOVER_TEST=hello_from_shell1 && cd /tmp"
        )

        print("Shell 1 setup:", result)
        assert result["exit_code"] == 0

        # 4. Run another command in the SAME shell.
        # The variable and current directory should remain.
        result = provider.send_to_shell(
            sandbox_id,
            shell1,
            'printf "%s|%s" "$HANDOVER_TEST" "$PWD"'
        )

        print("Persistent state:", result)

        assert result["exit_code"] == 0
        assert "hello_from_shell1" in result["output"]
        assert "/tmp" in result["output"]

        # 5. Create a file in the shared workspace.
        provider.write_file(
            sandbox_id,
            "shared.txt",
            "Hello from shared workspace!"
        )

        # 6. Read that same file from shell 2.
        result = provider.send_to_shell(
            sandbox_id,
            shell2,
            "cat /workspace/shared.txt"
        )

        print("Shared workspace:", result)

        assert result["exit_code"] == 0
        assert "Hello from shared workspace!" in result["output"]

        # 7. Close shell 1 only.
        provider.close_shell(sandbox_id, shell1)
        shell1 = None

        assert len(provider.list_shells(sandbox_id)) == 1

        # 8. Shell 2 and the shared workspace should still work.
        result = provider.send_to_shell(
            sandbox_id,
            shell2,
            "cat /workspace/shared.txt"
        )

        assert result["exit_code"] == 0
        assert "Hello from shared workspace!" in result["output"]

        print("\nALL PERSISTENT SHELL TESTS PASSED!")

    finally:
        # Closing the sandbox also closes all remaining shells.
        provider.terminate(sandbox_id)
        print("Sandbox terminated.")


if __name__ == "__main__":
    test_persistent_shells()
