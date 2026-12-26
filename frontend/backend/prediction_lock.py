
from threading import RLock

# Shared lock for prediction submission and ball creation.
# Works when FastAPI and simulator run in the same process.
prediction_lock = RLock()
