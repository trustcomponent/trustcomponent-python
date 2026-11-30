from trustcomponent._api.api_client import ApiClient
from trustcomponent._api.api.captcha_verifications_api import CaptchaVerificationsApi
from trustcomponent._api.api.analytics_server_events_api import AnalyticsServerEventsApi
from trustcomponent._api.api.analytics_websites_api import AnalyticsWebsitesApi
from trustcomponent._api.api.monitoring_monitors_api import MonitoringMonitorsApi
from trustcomponent._api.api.tax_validation_validations_api import TaxValidationValidationsApi
from trustcomponent._api.api.tax_validation_schedules_api import TaxValidationSchedulesApi
from trustcomponent._api.api.tax_validation_validation_results_api import TaxValidationValidationResultsApi
from trustcomponent._api.api.platform_projects_api import PlatformProjectsApi
from trustcomponent._api.api.platform_events_api import PlatformEventsApi


class CaptchaModuleBase:
    def __init__(self, api_client: ApiClient) -> None:
        self.verifications = CaptchaVerificationsApi(api_client)


class AnalyticsModule:
    def __init__(self, api_client: ApiClient) -> None:
        self.server_events = AnalyticsServerEventsApi(api_client)
        self.websites = AnalyticsWebsitesApi(api_client)


class MonitoringModule:
    def __init__(self, api_client: ApiClient) -> None:
        self.monitors = MonitoringMonitorsApi(api_client)


class TaxValidationModule:
    def __init__(self, api_client: ApiClient) -> None:
        self.validations = TaxValidationValidationsApi(api_client)
        self.schedules = TaxValidationSchedulesApi(api_client)
        self.validation_results = TaxValidationValidationResultsApi(api_client)


class PlatformModule:
    def __init__(self, api_client: ApiClient) -> None:
        self.projects = PlatformProjectsApi(api_client)
        self.events = PlatformEventsApi(api_client)


SDK_VERSION = '0.0.1-beta.7'
API_VERSION = '0.0.1-beta.7'
