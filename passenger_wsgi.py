import sys, os

# Add the project directory to the sys.path
sys.path.append(os.getcwd())

# Import the Flask app
# 'app' is the filename (app.py), 'app' is the Flask instance name
from app import app as application
