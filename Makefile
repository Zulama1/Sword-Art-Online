.PHONY: vision vision-debug hud test sync

sync:
	cd vision_service && uv sync --extra dev

test:
	cd vision_service && uv run pytest

vision:
	cd vision_service && uv run augma-vision

vision-debug:
	cd vision_service && uv run augma-vision --debug

hud:
	godot4 --path hud_client
