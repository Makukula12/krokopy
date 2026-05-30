from krokopy.controller import KrokoController

_controller: KrokoController | None = None


def set_controller(controller: KrokoController) -> None:
    global _controller
    _controller = controller


def get_controller() -> KrokoController:
    if _controller is None:
        error_message = "Controller not initialized"
        raise RuntimeError(error_message)

    return _controller
