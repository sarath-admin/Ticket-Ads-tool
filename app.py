from flask import Flask, render_template, request, jsonify, session, send_file
import os
from datetime import datetime
import pandas as pd
import io
from bson.objectid import ObjectId
from pymongo import MongoClient

app = Flask(__name__)
app.secret_key = 'adspaas_secure_key_secret_Ads3335'  # Production: Use environment variable

# --- Database Setup ---
MONGO_URI = os.getenv('MONGO_URI', 'mongodb://localhost:27017/')
db = None

try:
    print(f"Attempting to connect to MongoDB at {MONGO_URI}")
    client = MongoClient(MONGO_URI, serverSelectionTimeoutMS=2000)
    client.server_info() # Trigger connection check
    db = client['adspaas_it_system']
    print("Connected to real MongoDB.")
except Exception as e:
    print(f"MongoDB connection failed: {e}. Falling back to Mongomock.")
    import mongomock
    client = mongomock.MongoClient()
    db = client['adspaas_it_system']
    print("Connected to Mongomock.")

# Collections
tickets_col = db['tickets']
stocks_col = db['stocks']
users_col = db['users'] # Optional if we want to store users, but for now prompt relies on dynamic login

# --- Routes ---

@app.route('/')
def home():
    return render_template('index.html')

# --- API: Login ---
@app.route('/api/login', methods=['POST'])
def api_login():
    data = request.json
    role = data.get('role')

    if role == 'Admin':
        password = data.get('password')
        if password == 'Ads3335@':
            session['user'] = {'name': 'Administrator', 'role': 'Admin', 'dept': 'IT'}
            return jsonify({'success': True, 'user': session['user']})
        else:
            return jsonify({'success': False, 'message': 'Invalid Password'}), 401

    elif role == 'User':
        name = data.get('name')
        dept = data.get('dept')
        if name and dept:
            session['user'] = {'name': name, 'role': 'User', 'dept': dept}
            return jsonify({'success': True, 'user': session['user']})
        else:
            return jsonify({'success': False, 'message': 'Name and Department required'}), 400

    return jsonify({'success': False, 'message': 'Invalid Role'}), 400

@app.route('/api/logout', methods=['POST'])
def api_logout():
    session.clear()
    return jsonify({'success': True})

# --- API: Tickets ---
@app.route('/api/tickets', methods=['GET', 'POST'])
def api_tickets():
    if 'user' not in session:
        return jsonify({'error': 'Unauthorized'}), 401

    user = session['user']

    if request.method == 'GET':
        # Admin/IT see all, others see their department's tickets
        query = {}
        if user['role'] != 'Admin' and user['dept'] != 'IT':
            query['department'] = user['dept']

        tickets = list(tickets_col.find(query).sort('created_at', -1))

        # Serialize ObjectId and Dates
        for t in tickets:
            t['id'] = str(t['_id'])
            del t['_id']
            # Ensure dates are strings
            if isinstance(t.get('created_at'), datetime):
                t['created_at'] = t['created_at'].strftime('%Y-%m-%d')
            if isinstance(t.get('attended_at'), datetime):
                t['attended_at'] = t['attended_at'].strftime('%b %d, %I:%M %p')
            if isinstance(t.get('closed_at'), datetime):
                t['closed_at'] = t['closed_at'].strftime('%b %d, %I:%M %p')

        return jsonify(tickets)

    elif request.method == 'POST':
        data = request.json
        new_ticket = {
            'title': data.get('title'),
            'description': data.get('description'),
            'priority': data.get('priority'),
            'department': data.get('department'),
            'raiser': data.get('raiser'),
            'status': 'Open',
            'created_by': user['name'],
            'created_at': datetime.now()
        }
        result = tickets_col.insert_one(new_ticket)
        return jsonify({'success': True, 'id': str(result.inserted_id)})

@app.route('/api/tickets/<ticket_id>', methods=['PUT', 'DELETE'])
def api_ticket_detail(ticket_id):
    if 'user' not in session: return jsonify({'error': 'Unauthorized'}), 401
    user = session['user']

    # Permission Check (Simple: Only Admin/IT can update status/delete, User can maybe edit? For now strict)
    if user['role'] != 'Admin' and user['dept'] != 'IT':
        return jsonify({'error': 'Permission Denied'}), 403

    if request.method == 'PUT':
        data = request.json
        updates = {}
        if 'status' in data:
            status = data['status']
            updates['status'] = status
            if status == 'Resolved':
                updates['attended_at'] = datetime.now()
            elif status == 'Closed':
                updates['closed_at'] = datetime.now()
                if 'resolution' in data:
                    updates['resolution'] = data['resolution']

        if updates:
            tickets_col.update_one({'_id': ObjectId(ticket_id)}, {'$set': updates})
            return jsonify({'success': True})
        return jsonify({'success': False, 'message': 'No updates provided'})

    elif request.method == 'DELETE':
        tickets_col.delete_one({'_id': ObjectId(ticket_id)})
        return jsonify({'success': True})

# --- API: Stocks ---
@app.route('/api/stocks', methods=['GET', 'POST'])
def api_stocks():
    if 'user' not in session: return jsonify({'error': 'Unauthorized'}), 401

    if request.method == 'GET':
        stocks = list(stocks_col.find().sort('name', 1))
        for s in stocks:
            s['id'] = str(s['_id'])
            del s['_id']
        return jsonify(stocks)

    elif request.method == 'POST':
        if session['user']['role'] != 'Admin': return jsonify({'error': 'Permission Denied'}), 403
        data = request.json
        new_stock = {
            'name': data.get('name'),
            'vendor': data.get('vendor'),
            'quantity': data.get('quantity'),
            'purchase_date': data.get('purchaseDate')
        }
        result = stocks_col.insert_one(new_stock)
        return jsonify({'success': True, 'id': str(result.inserted_id)})

@app.route('/api/stocks/<stock_id>', methods=['DELETE'])
def api_delete_stock(stock_id):
    if 'user' not in session: return jsonify({'error': 'Unauthorized'}), 401
    if session['user']['role'] != 'Admin': return jsonify({'error': 'Permission Denied'}), 403

    stocks_col.delete_one({'_id': ObjectId(stock_id)})
    return jsonify({'success': True})

# --- API: Export ---
@app.route('/api/export/<type>', methods=['GET'])
def api_export(type):
    if 'user' not in session: return jsonify({'error': 'Unauthorized'}), 401

    if type == 'tickets':
        # Filter logic can be added via query params
        data = list(tickets_col.find())
        # Clean up for excel
        export_data = []
        for t in data:
            export_data.append({
                'ID': str(t['_id']),
                'Title': t.get('title'),
                'Status': t.get('status'),
                'Department': t.get('department'),
                'Raiser': t.get('raiser'),
                'Priority': t.get('priority'),
                'Created At': t.get('created_at'),
                'Resolution': t.get('resolution', ''),
                'Closed At': t.get('closed_at', '')
            })
        df = pd.DataFrame(export_data)
        filename = f"Tickets_Report_{datetime.now().strftime('%Y%m%d')}.xlsx"

    elif type == 'stock':
        data = list(stocks_col.find())
        export_data = []
        for s in data:
            export_data.append({
                'ID': str(s['_id']),
                'Item Name': s.get('name'),
                'Vendor': s.get('vendor'),
                'Quantity': s.get('quantity'),
                'Purchase Date': s.get('purchase_date')
            })
        df = pd.DataFrame(export_data)
        filename = f"Stock_Report_{datetime.now().strftime('%Y%m%d')}.xlsx"
    else:
        return jsonify({'error': 'Invalid type'}), 400

    output = io.BytesIO()
    with pd.ExcelWriter(output, engine='openpyxl') as writer:
        df.to_excel(writer, index=False, sheet_name='Report')
    output.seek(0)

    return send_file(output, download_name=filename, as_attachment=True)

if __name__ == '__main__':
    # Use 0.0.0.0 for external access if needed, though mostly local here
    app.run(debug=True, port=5000, host='0.0.0.0')
