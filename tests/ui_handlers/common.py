#!/usr/bin/python3
# -*- coding: utf-8 -*-

from functools import partial
from logging import Logger
from os import getenv, listdir
from pathlib import Path
from time import sleep, time
from typing import Any, Optional
from urllib.parse import urlparse

from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.firefox.options import Options
from selenium.webdriver.firefox.service import Service
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

from utils.ui import PAGE_LOAD_TIMEOUT_SECONDS, assert_button_click, on_page


class UiContext:
    def __init__(self, LOGGER: Logger, driver: webdriver.Firefox, driver_wait: WebDriverWait):
        self.LOGGER = LOGGER
        self.driver = driver
        self.wait = driver_wait
        self.base_url: str = ""
        self.saved_data: dict[str, Any] = {}


def build_driver(LOGGER: Logger, accept_insecure_certs: bool = True, console: Optional[Any] = None) -> webdriver.Firefox:
    """`console`: a ui_handlers.console.ConsoleCollector. When given, the session speaks WebDriver BiDi and feeds it the page's log."""
    firefox_options = Options()
    local_geckodriver = "geckodriver" in listdir(Path.cwd())

    if getenv("HEADLESS") or not local_geckodriver:
        firefox_options.add_argument("--headless")
        firefox_options.add_argument("--width=1920")
        firefox_options.add_argument("--height=1080")
    firefox_options.log.level = "trace"  # type: ignore
    # The gateway advertises HTTP/3 (Alt-Svc) and the stack never completes a QUIC handshake: each probe Firefox
    # makes on a fresh connection is logged by nginx as "quic fixed bit is not set". Keep Firefox on TCP/h2.
    firefox_options.set_preference("network.http.http3.enable", False)
    # example.com is a real domain with public AAAA records: without this Firefox can leave the test stack over IPv6.
    firefox_options.set_preference("network.dns.localDomains", "www.example.com,app1.example.com,app2.example.com,app3.example.com,reader.example.com")

    if accept_insecure_certs:
        firefox_options.accept_insecure_certs = True

    if console is not None:
        firefox_options.enable_bidi = True

    driver_func = partial(
        webdriver.Firefox,
        service=Service(
            executable_path="./geckodriver" if local_geckodriver else "/usr/local/bin/geckodriver",
            log_output="./geckodriver.log",
        ),
        options=firefox_options,
    )

    LOGGER.info("🦊 Starting Firefox ...")
    driver = driver_func()
    if console is not None:
        # Before the first navigation, so errors raised while the first page loads are not missed
        console.attach(driver)
    return driver


def get_wait(driver: webdriver.Firefox, timeout: int = 30) -> WebDriverWait:
    return WebDriverWait(driver, timeout)


def maybe_sleep(LOGGER: Logger, seconds: float | int | None) -> None:
    if seconds and seconds > 0:
        LOGGER.info(f"🦊 Sleeping for {seconds} seconds ...")
        sleep(seconds)


def open_raw_mode(LOGGER: Logger, driver: webdriver.Firefox) -> None:
    """Switch a settings page to Raw and return once the page itself is in Raw mode."""
    # Bootstrap switches the pane even before the page script has bound its handlers, and the save then posts the
    # previous mode's form. The script turns the Raw editor into an ACE one in the same task that binds them.
    WebDriverWait(driver, PAGE_LOAD_TIMEOUT_SECONDS).until(EC.presence_of_element_located((By.CSS_SELECTOR, "#raw-config-editor.ace_editor")))
    assert_button_click(LOGGER, driver, "//button[@data-bs-target='#navs-modes-raw' and not(ancestor::div[@id='floating-modes-menu'])]")
    WebDriverWait(driver, 30).until(
        lambda d: "mode=raw" in urlparse(d.current_url).query and d.find_elements(By.CSS_SELECTOR, "#navs-modes-raw.active"),
        "the settings page never switched to Raw mode",
    )


def click_save(LOGGER: Logger, driver: webdriver.Firefox, selector: str) -> None:
    """Click a save button and return once the form and the loading page behind it are gone."""
    page = driver.find_element(By.TAG_NAME, "html")
    assert_button_click(LOGGER, driver, selector)
    WebDriverWait(driver, 30).until(EC.staleness_of(page), "the save button did not submit the page")
    # Navigating while the loading page is up would be undone by its own redirect.
    WebDriverWait(driver, PAGE_LOAD_TIMEOUT_SECONDS).until(lambda d: not on_page(d, "loading"), "the save never left the loading page")


def fresh_totp_code(LOGGER: Logger, ctx: UiContext) -> str:
    """Next TOTP code, from a 30 s window the UI has not seen a code from yet.

    The UI consumes the counter of every code it accepts (`Totp.verify_totp` -> `use_ui_user_totp`),
    enrollment included, and refuses any code that does not advance it. A spec that enrolls and then
    logs in within the same window would be rejected with "The token is invalid".
    """
    last = ctx.saved_data.get("totp_counter", -1)
    wait = (last + 1) * 30 - time()
    if wait > 0:
        LOGGER.info(f"🦊 Waiting {wait:.0f} seconds for the next TOTP window ...")
        sleep(wait + 1)
    ctx.saved_data["totp_counter"] = int(time() // 30)
    return ctx.saved_data["totp"].now()
