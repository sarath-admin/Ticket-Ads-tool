from flask import Flask, render_template, request, redirect, url_for, session, jsonify, flash
from pymongo import MongoClient
import os
from datetime import datetime

app = Flask(__name__)
app.secret_key = 'adspaas_secure_key_secret'  # Change this to a secure random key in production

# MongoDB Setup
from dotenv import load_dotenv
load_dotenv()

MONGO_URI = os.getenv('MONGO_URI', 'mongodb://localhost:27017/')
db = None

try:
    client = MongoClient(MONGO_URI, serverSelectionTimeoutMS=5000)
    # Check connection immediately
    client.server_info()
    
    db = client['adspaas_it_system']
    print("Connected to MongoDB successfully!")
    
    # Seed Admin User if not exists
    users_collection = db['users']
    if users_collection.count_documents({}) == 0:
        admin_user = {
            "username": "admin",
            "password": "admin123",  # In production, use hashed passwords!
            "role": "Admin",
            "department": "IT"
        }
        users_collection.insert_one(admin_user)
        print("Default admin user created: admin / admin123")

except Exception as e:
    print(f"Error connecting to MongoDB: {e}")
    # We continue, but DB operations will fail. 
    # In a real production app, we might want to halt or set a flag to show maintenance page.

@app.route('/')
def home():
    if 'username' in session:
        return redirect(url_for('dashboard'))
    return redirect(url_for('login'))

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        
        user = db.users.find_one({'username': username, 'password': password})
        if user:
            session['username'] = user['username']
            session['role'] = user['role']
            session['department'] = user['department']
            return redirect(url_for('dashboard'))
        else:
            flash('Invalid username or password', 'error')
            
    return render_template('login.html')

@app.route('/logout')
def logout():
    session.clear()
    flash('You have been logged out.', 'info')
    return redirect(url_for('login'))

from bson.objectid import ObjectId

@app.route('/dashboard')
def dashboard():
    if 'username' not in session:
        return redirect(url_for('login'))
    
    # Calculate stats
    total_tickets = db.tickets.count_documents({})
    open_tickets = db.tickets.count_documents({'status': 'Open'})
    resolved_tickets = db.tickets.count_documents({'status': 'Resolved'})
    closed_tickets = db.tickets.count_documents({'status': 'Closed'})
    
    stats = {
        'total': total_tickets,
        'open': open_tickets,
        'resolved': resolved_tickets,
        'closed': closed_tickets
    }
    
    return render_template('dashboard.html', stats=stats)

@app.route('/tickets/new', methods=['GET', 'POST'])
def submit_ticket():
    if 'username' not in session: return redirect(url_for('login'))
    
    if request.method == 'POST':
        ticket = {
            'title': request.form['title'],
            'description': request.form['description'],
            'priority': request.form['priority'],
            'status': 'Open',
            'created_by': session['username'],
            'department': session.get('department', 'Unknown'),
            'created_at': datetime.now()
        }
        db.tickets.insert_one(ticket)
        flash('Ticket submitted successfully!', 'success')
        return redirect(url_for('dashboard'))
        
    return render_template('tickets_new.html')

@app.route('/tickets/my')
def tickets():
    if 'username' not in session: return redirect(url_for('login'))
    user_tickets = db.tickets.find({'created_by': session['username']}).sort('created_at', -1)
    return render_template('tickets_my.html', tickets=user_tickets)

@app.route('/tickets/all')
def all_tickets():
    if 'username' not in session: return redirect(url_for('login'))
    # Only Admin or IT can view all tickets
    if session.get('role') not in ['Admin', 'IT']:
        flash('Access denied.', 'error')
        return redirect(url_for('dashboard'))
        
    all_tickets = db.tickets.find().sort('created_at', -1)
    return render_template('tickets_all.html', tickets=all_tickets)

@app.route('/tickets/status/<ticket_id>', methods=['POST'])
def update_ticket_status(ticket_id):
    if 'username' not in session: return redirect(url_for('login'))
    
    new_status = request.form['status']
    db.tickets.update_one({'_id': ObjectId(ticket_id)}, {'$set': {'status': new_status}})
    flash(f'Ticket status updated to {new_status}.', 'success')
    return redirect(url_for('all_tickets'))

import pandas as pd
import io
from flask import send_file

@app.route('/stocks', methods=['GET', 'POST'])
def stocks():
    if 'username' not in session: return redirect(url_for('login'))
    
    if request.method == 'POST':
        stock_id = request.form.get('stock_id')
        item_data = {
            'item_name': request.form['item_name'],
            'quantity': int(request.form['quantity']),
            'description': request.form['description'],
            'last_updated': datetime.now()
        }
        
        if stock_id:
            # Update existing
            db.stocks.update_one({'_id': ObjectId(stock_id)}, {'$set': item_data})
            flash('Stock updated successfully', 'success')
        else:
            # Create new
            db.stocks.insert_one(item_data)
            flash('Stock added successfully', 'success')
            
        return redirect(url_for('stocks'))

    stocks_list = db.stocks.find().sort('item_name', 1)
    return render_template('stock.html', stocks=stocks_list)

@app.route('/stocks/delete/<stock_id>')
def delete_stock(stock_id):
    if 'username' not in session: return redirect(url_for('login'))
    if session.get('role') not in ['Admin', 'IT']:
        flash('Permission denied', 'error')
        return redirect(url_for('stocks'))
        
    db.stocks.delete_one({'_id': ObjectId(stock_id)})
    flash('Stock item deleted', 'success')
    return redirect(url_for('stocks'))

@app.route('/reports')
def reports():
    if 'username' not in session: return redirect(url_for('login'))
    return render_template('reports.html', today=datetime.now().strftime('%Y-%m-%d'))

@app.route('/reports/export', methods=['POST'])
def export_report():
    if 'username' not in session: return redirect(url_for('login'))
    
    report_type = request.form.get('type')
    
    if report_type == 'tickets':
        # Fetch tickets
        tickets = list(db.tickets.find())
        if not tickets:
            flash('No data to export', 'warning')
            return redirect(url_for('reports'))
            
        # Convert to DataFrame
        for t in tickets:
            t['_id'] = str(t['_id']) # Convert ObjectId to string
            t['created_at'] = t['created_at'].strftime('%Y-%m-%d %H:%M:%S')
            
        df = pd.DataFrame(tickets)
        filename = f'ticket_report_{datetime.now().strftime("%Y%m%d")}.xlsx'
        
    elif report_type == 'stock':
        stocks = list(db.stocks.find())
        if not stocks:
            flash('No data to export', 'warning')
            return redirect(url_for('reports'))
            
        for s in stocks:
            s['_id'] = str(s['_id'])
            s['last_updated'] = s['last_updated'].strftime('%Y-%m-%d %H:%M:%S')
            
        df = pd.DataFrame(stocks)
        filename = f'stock_report_{datetime.now().strftime("%Y%m%d")}.xlsx'
    
    # Save to memory buffer
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine='openpyxl') as writer:
        df.to_excel(writer, index=False, sheet_name='Report')
    
    output.seek(0)
    
    return send_file(output, download_name=filename, as_attachment=True)

if __name__ == '__main__':
    app.run(debug=True, port=5000)
