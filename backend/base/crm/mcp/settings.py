from pydantic_settings import BaseSettings


class McpSettings(BaseSettings):

    enabled: bool = False
