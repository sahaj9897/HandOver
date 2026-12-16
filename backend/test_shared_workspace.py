
from app.sandbox.providers.docker_provider import DockerProvider


def test_shared_workspace():
    provider = DockerProvider()
    sandbox_id = "shared-workspace-test"

    try:
        container_id = provider.create(sandbox_id)
        print("Container:", container_id)

        # Write a file.
        provider.write_file(
            sandbox_id,
            "shared.txt",
            "Hello from persistent Docker volume!"
        )

        # Read through the task container.
        result = provider.execute_command(
            sandbox_id,
            "cat /workspace/shared.txt"
        )

        print("File contents:", result["output"])

        assert result["exit_code"] == 0
        assert "Hello from persistent Docker volume!" in result["output"]

        # Verify the dedicated network exists.
        network = provider.client.networks.get(
            f"handover-network-{sandbox_id}"
        )

        print("Network:", network.name)

        # Verify the named volume exists.
        volume = provider.client.volumes.get(
            f"handover-workspace-{sandbox_id}"
        )

        print("Volume:", volume.name)

        print("\nSHARED WORKSPACE TEST PASSED!")

    finally:
        provider.terminate(sandbox_id)
        print("Sandbox and resources cleaned up.")


if __name__ == "__main__":
    test_shared_workspace()
