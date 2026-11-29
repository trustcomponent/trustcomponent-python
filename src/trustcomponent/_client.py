from __future__ import annotations

import base64
import json
import logging
import platform
import re
from typing import Callable, Optional
from urllib.parse import unquote, urlsplit, urlunsplit

import urllib3

from trustcomponent._api.configuration import Configuration
from trustcomponent._api.modules import API_VERSION, SDK_VERSION, AnalyticsModule, MonitoringModule, PlatformModule, TaxValidationModule
from trustcomponent._http import SdkApiClient
from trustcomponent.captcha import CaptchaModule

DEFAULT_HOST = "https://api.trustcomponent.com"
_INTEGRATION = re.compile(r"[a-z0-9][a-z0-9._-]{0,49}/\S{1,32}")
_logger = logging.getLogger("trustcomponent")


class TrustComponent:
    """Entry point of the SDK. ``TrustComponent("ak_…")`` is all most integrations need; keyword arguments change host,
    timeout, proxy, retries and the rest."""

    version = SDK_VERSION

    def __init__(
        self,
        api_key: str,
        *,
        host: str = DEFAULT_HOST,
        timeout: float = 30.0,
        proxy: Optional[str] = None,
        max_retries: int = 2,
        deprecation_warnings: bool = True,
        integration: Optional[str] = None,
        logger: Callable[[str], None] = _logger.warning,
    ) -> None:
        if not api_key or not api_key.strip():
            raise ValueError("api_key must not be empty")
        if integration is not None and not _INTEGRATION.fullmatch(integration):
            raise ValueError("integration must look like name/version, e.g. my-plugin/1.2.0")
        configuration = Configuration(host=host.rstrip("/"), access_token=api_key.strip(), retries=False, proxy=proxy)
        configuration.proxy, configuration.proxy_headers = _proxy_without_credentials(configuration.proxy)
        client = SdkApiClient(configuration, timeout, max(0, max_retries), deprecation_warnings, logger)
        client.user_agent = f"trustcomponent-python/{SDK_VERSION}"
        client.set_default_header("Authorization", f"Bearer {api_key.strip()}")
        client.set_default_header("TrustComponent-Sdk", _sdk_header(integration))
        self.captcha = CaptchaModule(client)
        self.analytics = AnalyticsModule(client)
        self.monitoring = MonitoringModule(client)
        self.tax_validation = TaxValidationModule(client)
        self.platform = PlatformModule(client)


def _proxy_without_credentials(proxy: Optional[str]):
    # urllib3 ignores credentials in a proxy url (given or from HTTPS_PROXY); they have to travel as Proxy-Authorization header
    if not proxy:
        return None, None
    parts = urlsplit(proxy)
    if parts.username is None:
        return proxy, None
    credentials = f"{unquote(parts.username)}:{unquote(parts.password or '')}"
    netloc = parts.hostname + (f":{parts.port}" if parts.port else "")
    return urlunsplit((parts.scheme, netloc, parts.path, parts.query, parts.fragment)), urllib3.make_headers(proxy_basic_auth=credentials)


def _sdk_header(integration: Optional[str]) -> str:
    metadata = {"sdk": "python", "version": SDK_VERSION, "api": API_VERSION, "runtime": f"python/{platform.python_version()}", "os": platform.system()}
    if integration:
        metadata["integration"] = integration
    return base64.b64encode(json.dumps(metadata, separators=(",", ":")).encode()).decode()
