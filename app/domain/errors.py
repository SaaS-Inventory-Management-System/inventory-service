
class LocationNotFoundError(Exception):
    pass

class LocationAlreadyExistsError(Exception):
    pass

class LocationInUseError(Exception):
    pass

class InsufficientStockError(Exception):
    pass

class TenantMismatchError(Exception):
    pass

class ArticleNotFoundError(Exception):
    pass

class StockMinimumNotFoundError(Exception):
    pass