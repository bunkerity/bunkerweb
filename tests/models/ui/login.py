from typing import Literal

from models.ui.step_base import StepBase


class Login(StepBase):
    type: Literal["login"] = "login"
    next_page: str = "home"
    username: str
    password: str
    remember: bool = False
    totp_secret: str = ""
    totp_code: str = ""
    login_success: bool = True
    totp_success: bool = True
    # Forget this browser's cookies first: the session already open stays alive on the server, as on another device
    new_device: bool = False


__all__ = ("Login",)
