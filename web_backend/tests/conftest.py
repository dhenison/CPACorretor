import os

# Modo nuvem (CPA_DATABASE_URL definido): roda test_cloud.py; o fluxo com PIN é só do modo local.
collect_ignore = ["test_api.py"] if os.environ.get("CPA_DATABASE_URL") else ["test_cloud.py"]
