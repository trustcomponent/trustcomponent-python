import base64
import json
import re
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from uuid import UUID

import pytest

from trustcomponent import TrustComponent
from trustcomponent._api.models.tax_validation_validation_create_params import TaxValidationValidationCreateParams
from trustcomponent.errors import ConflictError, ConnectionError, LockedError, NotFoundError, OperationRetiredError, RateLimitError, VerificationTokenInvalidError

ID = "cc2e2d5e-d1ef-4a7f-a7bd-dec5b37df47a"
T = "2020-01-01T13:30:05.941Z"
RESULT = {"captchaId": ID, "verificationId": ID, "isVerificationPassed": True, "score": 0.3, "decisionType": "STANDARD", "decisionAction": "ALLOW",
          "isGatewayFailoverActive": False, "isRiskScoringEnabled": True, "isMinimalDataModeEnabled": False, "origin": "https://example.com",
          "ipAddress": "1.2.3.4", "countryCode": "DE", "deviceFamily": "Desktop", "operatingSystem": "Linux", "browser": "Firefox",
          "verificationStartedAt": T, "verificationFinishedAt": T, "resultExpiresAt": T, "resultFirstFetchedAt": T, "resultLastFetchedAt": T}


def ok(headers=None):
    return 200, {"Content-Type": "application/json", **(headers or {})}, RESULT


def problem(status, code):
    return status, {"Content-Type": "application/problem+json"}, {"status": status, "code": code, "detail": "detail"}


@pytest.fixture
def server():
    requests, answers = [], []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            self.rfile.read(int(self.headers.get("Content-Length") or 0))
            requests.append(self)
            status, headers, body = answers[min(len(requests) - 1, len(answers) - 1)]
            data = b"" if body is None else body if isinstance(body, bytes) else json.dumps(body).encode()
            self.send_response(status)
            for k, v in headers.items():
                self.send_header(k, v)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        do_POST = do_DELETE = do_GET

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    warnings = []

    def client(*a, scheme="http", max_retries=2):
        answers.extend(a)
        return TrustComponent("ak_test", host=f"{scheme}://127.0.0.1:{httpd.server_address[1]}", integration="test-suite/1.0", logger=warnings.append,
                              max_retries=max_retries)

    yield client, requests, warnings
    httpd.shutdown()


def token(client_failover):
    return base64.b64encode(json.dumps({"verificationId": ID, "clientFailover": client_failover}).encode()).decode()


def test_sends_key_user_agent_and_metadata_and_decodes_the_widget_token(server):
    client, requests, _ = server
    result = client(ok()).captcha.get_verification_result(token(True))
    assert result.is_verification_passed is True
    assert requests[0].path == f"/captcha/v3/verifications/{ID}/results?clientFailover=true"
    assert requests[0].headers["Authorization"] == "Bearer ak_test"
    assert requests[0].headers["User-Agent"].startswith("trustcomponent-python/")
    metadata = json.loads(base64.b64decode(requests[0].headers["TrustComponent-Sdk"]))
    assert metadata["sdk"] == "python" and metadata["integration"] == "test-suite/1.0"


def test_an_invalid_widget_token_fails_before_any_request(server):
    client, requests, _ = server
    with pytest.raises(VerificationTokenInvalidError):
        client(ok()).captcha.get_verification_result("not-a-token")
    assert requests == []


def test_retries_503_and_429_with_retry_after_then_succeeds(server):
    client, requests, _ = server
    client((503, {}, None), (429, {"Retry-After": "0"}, None), ok()).captcha.verifications.get_result(UUID(ID))
    assert len(requests) == 3


def test_every_write_carries_one_idempotency_key_the_same_on_every_retry_and_a_key_of_the_caller_wins(server):
    client, requests, _ = server
    created = (201, {"Content-Type": "application/json"}, {"validationRequestId": ID, "taxIdentifierId": ID, "status": "PENDING",
                                                          "input": {"countryCode": "DE", "rawValue": "DE123456789", "scheme": "EU_VAT", "normalizedValue": "DE123456789", "customerMetadata": {}}})
    validations = client((503, {}, None), (502, {}, None), created, created, created, ok()).tax_validation.validations
    params = TaxValidationValidationCreateParams(country_code="DE", raw_value="DE123456789")
    validations.create_validation(UUID(ID), params)
    validations.create_validation(UUID(ID), params)
    validations.create_validation(UUID(ID), params, _headers={"Idempotency-Key": "order-4711"})
    client().captcha.verifications.get_result(UUID(ID))
    keys = [r.headers.get("Idempotency-Key") for r in requests]
    assert re.fullmatch(r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}", keys[0])
    assert keys[:3] == [keys[0]] * 3
    assert keys[3] != keys[0]
    assert keys[4] == "order-4711"
    assert keys[5] is None


def test_a_429_without_retry_after_is_final_and_not_retried(server):
    client, requests, _ = server
    with pytest.raises(RateLimitError):
        client((429, {}, None), ok()).captcha.verifications.get_result(UUID(ID))
    assert len(requests) == 1


def test_problem_details_become_typed_errors_with_the_code_of_the_api(server):
    client, _, _ = server
    with pytest.raises(NotFoundError) as e:
        client(problem(404, "validation_result_not_found")).tax_validation.validation_results.get_validation_result(UUID(ID))
    assert e.value.code == "validation_result_not_found" and e.value.status == 404


def test_a_project_locked_by_trustcomponent_is_its_own_error(server):
    client, _, _ = server
    with pytest.raises(LockedError) as e:
        client(problem(423, "project_locked")).tax_validation.validation_results.get_validation_result(UUID(ID))
    assert e.value.code == "project_locked" and not isinstance(e.value, ConflictError)


def test_a_client_failover_rejected_by_the_gateway_is_a_conflict(server):
    client, _, _ = server
    with pytest.raises(ConflictError):
        client((412, {}, {"reason": "CLIENT_FAILOVER_REJECTED"})).captcha.get_verification_result(token(True))


def test_a_deprecated_operation_warns_once_a_retired_one_asks_for_an_update(server):
    client, _, warnings = server
    deprecated = {"Deprecation": "@1799971200", "Sunset": "Thu, 15 Jul 2027 00:00:00 GMT"}
    tc = client(ok(deprecated), ok(deprecated), problem(410, "operation_retired"))
    tc.captcha.verifications.get_result(UUID(ID))
    tc.captcha.verifications.get_result(UUID(ID))
    assert len(warnings) == 1 and "15 Jul 2027" in warnings[0]
    with pytest.raises(OperationRetiredError):
        tc.platform.projects.get_projects()


def test_proxy_credentials_travel_as_proxy_authorization_header():
    from trustcomponent._client import _proxy_without_credentials

    url, headers = _proxy_without_credentials("http://user:p%40ss@proxy.example.com:3128")
    assert url == "http://proxy.example.com:3128"
    assert headers == {"proxy-authorization": "Basic " + base64.b64encode(b"user:p@ss").decode()}
    assert _proxy_without_credentials("http://proxy.example.com:3128") == ("http://proxy.example.com:3128", None)
    assert _proxy_without_credentials(None) == (None, None)


def test_integration_that_is_not_name_slash_version_fails_when_the_client_is_built():
    with pytest.raises(ValueError, match="integration must look like name/version"):
        TrustComponent("ak_test", integration="My Plugin")
    TrustComponent("ak_test", integration="trustcomponent-wordpress-plugin/1.2.3")


def test_a_tls_failure_is_retried_and_then_a_connection_error_with_the_original_as_cause(server):
    client, requests, _ = server
    with pytest.raises(ConnectionError) as e:
        client(ok(), scheme="https", max_retries=1).captcha.verifications.get_result(UUID(ID))
    assert e.value.status == 0 and e.value.__cause__ is not None
    assert len(requests) == 0


def test_an_unreachable_host_is_a_connection_error():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    with pytest.raises(ConnectionError) as e:
        TrustComponent("ak_test", host=f"http://127.0.0.1:{port}", max_retries=0).captcha.verifications.get_result(UUID(ID))
    assert e.value.__cause__ is not None


def test_an_answer_that_cannot_be_read_is_a_connection_error_and_not_retried(server):
    client, requests, _ = server
    with pytest.raises(ConnectionError) as e:
        client((200, {"Content-Type": "application/json"}, b"<html>proxy login</html>"), ok()).captcha.verifications.get_result(UUID(ID))
    assert e.value.status == 0 and e.value.__cause__ is not None
    assert len(requests) == 1
