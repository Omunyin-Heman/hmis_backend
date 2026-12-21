from abc import ABC, abstractmethod


class BaseAIProvider(ABC):
    """
    Base class for every AI provider.
    """

    @abstractmethod
    def generate(self, prompt: str):
        pass

    @abstractmethod
    def chat(self, messages):
        pass

    @abstractmethod
    def embeddings(self, text: str):
        pass