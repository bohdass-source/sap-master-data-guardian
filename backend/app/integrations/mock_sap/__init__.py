"""Local stand-in for a remote source system. It does not imitate any SAP interface."""

# Reported by /health, so that another service on the same port is not mistaken for the mock.
SERVICE_NAME = "guardian-mock-source"
