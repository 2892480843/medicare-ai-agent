class EvidenceSentinelError(Exception):
    pass


class KnowsAPIError(EvidenceSentinelError):
    pass


class KnowsRateLimitError(KnowsAPIError):
    pass


class KnowsTimeoutError(KnowsAPIError):
    pass


class LLMError(EvidenceSentinelError):
    pass


class ParsingError(EvidenceSentinelError):
    pass
