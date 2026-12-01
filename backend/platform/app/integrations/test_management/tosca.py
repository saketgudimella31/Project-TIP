from app.integrations.test_management.base import MockTestManagementProvider


class ToscaProvider(MockTestManagementProvider):
    def __init__(self) -> None:
        super().__init__("tosca")
