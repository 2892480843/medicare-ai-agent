class EvidenceLensError(Exception):
    pass


class KnowsAPIError(EvidenceLensError):
    pass


class KnowsRateLimitError(KnowsAPIError):
    pass


class KnowsTimeoutError(KnowsAPIError):
    pass


class LLMError(EvidenceLensError):
    pass


class ParsingError(EvidenceLensError):
    pass
