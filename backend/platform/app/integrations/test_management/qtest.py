from app.integrations.test_management.base import MockTestManagementProvider


class QTestProvider(MockTestManagementProvider):
    def __init__(self) -> None:
        super().__init__("qtest")
