import os
from flask import Flask, render_template, request, url_for, redirect, flash, session
from flask_pymongo import PyMongo
from flask_bcrypt import Bcrypt
from dotenv import load_dotenv
from uuid import uuid4
from datetime import datetime
from utils import timestamp

app = Flask(__name__)

load_dotenv(override=True)

app.secret_key = os.getenv('APP_SECRET_KEY')
app.config["MONGO_URI"] = os.getenv('MONGO_URI')
bcrypt = Bcrypt(app) 
mongo = PyMongo(app)
app.jinja_env.globals.update(format=format)

# Database collections
users = mongo.db.Users


@app.route('/signup', methods=['GET', 'POST'])
def signup_page():
    if request.method == 'POST':
        username = request.form.get('username', None)
        email = request.form.get('email', None)
        password = request.form.get('password', None)

        if not email or not password or not username:
            flash(message="Invalid signup data", category="danger")
            return redirect(url_for('signup_page'))

        # Check if email is taken
        if users.find_one({'email': email}):
            flash(message="A user with the provided email exists", category="warning")
            return redirect(url_for('signup_page'))
        
        password = bcrypt.generate_password_hash(password, 12).decode()
        user_id = str(uuid4().hex)
        users.insert_one({
            'username': username,
            'email': email,
            'password': password,
            'user_id': user_id,
            'debts': 0.0,
            'debts_display': '0.00',
            'dough': 0.0,
            'dough_display': '0.00',
            'dough_categories': [new_dough_category(
                'Spendable Funds', category_id=SPENDABLE_CATEGORY_ID, is_default=True
            )],
            'savings': [],
            'transactions': [],
            'created_at': timestamp(),
            'last_login': timestamp()
        })
        flash(message="Welcome to debts and dough", category="success")
        session['user_id'] = user_id
        return redirect(url_for('home_page'))
    
    return render_template('signup.html', title='Signup')


@app.route('/login', methods=['GET', 'POST'])
def login_page():    
    if request.method == 'POST':
        email = request.form.get('email', None)
        password = request.form.get('password', None)

        if not email or not password:
            flash(message="Invalid login data", category="danger")
            return redirect(url_for('login_page'))

        # Check if email is exists
        user = users.find_one_and_update(
            {'email': email},
            {'$set': {'last_login': timestamp()}}
        )
        if not user:
            flash(message="Email not found", category="danger")
            return redirect(url_for('login_page'))
        
        user_password = user.get('password')
        if not bcrypt.check_password_hash(user_password, password):
            flash(message=f"Invalid password for {email}", category='danger')
            return redirect(url_for('login_page'))

        session['user_id'] = user.get('user_id')
        return redirect(url_for('home_page'))
    else:
        if session.get('user_id'):
            return redirect(url_for('home_page'))
        return render_template('login.html', title='Login')


@app.route('/logout')
def logout():
    session.pop('user_id')
    return redirect(url_for('login_page'))


@app.route('/')
def home_page():
    user_id = session.get('user_id')
    if not user_id:
        return redirect(url_for('login_page'))
    
    user = users.find_one({'user_id': user_id}, {'_id': 0})
    if not user:
        session.pop('user_id')
        return redirect(url_for('login_page'))
    
    transactions = user.get('transactions', [])
    
    debt_labels = []
    debt_values = []
    dough_labels = []
    dough_values = []

    current_debt = 0.0
    current_dough = 0.0

    # Sort transactions by date to ensure correct cumulative sum
    transactions.sort(key=lambda x: datetime.strptime(x.get('created_at', '').split(' ')[0], '%Y-%m-%d'))

    for transaction in transactions:
        date = transaction.get('created_at', '').split(' ')[0]
        amount = transaction['amount']
        transaction_type = transaction['type']

        if transaction_type == 'debt':
            if transaction['description'] == 'Increased Debt':
                current_debt += amount
            elif transaction['description'] == 'Reduced Debt':
                current_debt -= amount
            debt_labels.append(date)
            debt_values.append(current_debt)
        elif transaction_type == 'dough':
            if transaction['description'] == 'Increased Dough':
                current_dough += amount
            elif transaction['description'] == 'Reduced Dough':
                current_dough -= amount
            dough_labels.append(date)
            dough_values.append(current_dough)

    debt_chart_data = {
        'labels': debt_labels,
        'values': debt_values
    }
    dough_chart_data = {
        'labels': dough_labels,
        'values': dough_values
    }

    # Calculate total savings for display
    savings_list = user.get('savings', [])
    total_savings = sum(goal.get('current_amount', 0) for goal in savings_list)
    user['total_savings_display'] = format(total_savings, ',.2f')

    # Dough breakdown by category, Spendable Funds first
    dough_categories = sorted(ensure_dough_categories(user), key=lambda c: not c.get('is_default'))

    return render_template('index.html', title='Home page', user=user,
                           debt_chart_data=debt_chart_data,
                           dough_chart_data=dough_chart_data,
                           dough_categories=dough_categories)


@app.route('/tracking-history')
def tracking_history_page():
    user_id = session.get('user_id')
    if not user_id:
        return redirect(url_for('login_page'))
    
    user = users.find_one({'user_id': user_id}, {'_id': 0})
    if not user:
        session.pop('user_id')
        return redirect(url_for('login_page'))
    
    user['transactions'] = user.get('transactions', [])[::-1]
    return render_template('tracking_history_page.html', title='Tracking History', user=user)


@app.route('/debts', methods=['GET', 'POST'])
def debts_page():
    user_id = session.get('user_id')
    if not user_id:
        return redirect(url_for('login_page'))
    
    user = users.find_one({'user_id': user_id}, {'_id': 0})
    if not user:
        session.pop('user_id')
        return redirect(url_for('login_page'))
    
    if request.method == 'POST':
        increase_debt = request.form.get('increase_debt')
        reduce_debt = request.form.get('reduce_debt')

        if increase_debt:
            # create_transaction_debt(increase_debt, 'increase_debt', users)
            increase_debt = float(increase_debt)
            debt_display = user.get('debts') + increase_debt
            users.update_one(
                {'user_id': user_id},
                {'$push': {
                    'transactions': {
                        'type': 'debt',
                        'description': 'Increased Debt',
                        'amount': increase_debt,
                        'amount_display': format(increase_debt, ',.2f'),
                        'created_at': timestamp()
                    }
                },
                '$inc': {
                    'debts': increase_debt,
                },
                '$set': {
                    'debts_display': format(debt_display, ',.2f')
                }}
            )
        elif reduce_debt:
            reduce_debt = float(reduce_debt)
            debt_display = user.get('debts') - reduce_debt
            users.update_one(
                {'user_id': user_id},
                {'$push': {
                    'transactions': {
                        'type': 'debt',
                        'description': 'Reduced Debt',
                        'amount': reduce_debt,
                        'amount_display': format(reduce_debt, ',.2f'),
                        'created_at': timestamp()
                    }
                },
                '$inc': {
                    'debts': - reduce_debt,
                },
                '$set': {
                    'debts_display': format(debt_display, ',.2f')
                }}
            )
        return redirect(url_for('debts_page'))         
     
    user['transactions'] = user.get('transactions', [])[::-1]
    return render_template('debts.html', title='Debts', user=user)


SPENDABLE_CATEGORY_ID = 'spendable'


def new_dough_category(name, category_id=None, amount=0.0, is_default=False):
    return {
        'category_id': category_id or str(uuid4().hex),
        'name': name,
        'amount': amount,
        'is_default': is_default,
        'created_at': timestamp()
    }


def ensure_dough_categories(user):
    """Return the user's dough categories, creating the default
    'Spendable Funds' category (holding the existing dough balance)
    for users created before categories existed."""
    categories = user.get('dough_categories')
    if categories:
        return categories

    spendable = new_dough_category(
        'Spendable Funds',
        category_id=SPENDABLE_CATEGORY_ID,
        amount=float(user.get('dough', 0.0)),
        is_default=True
    )
    users.update_one(
        {'user_id': user['user_id'], 'dough_categories': {'$exists': False}},
        {'$set': {'dough_categories': [spendable]}}
    )
    return [spendable]


def parse_amount(raw):
    """Parse a positive money amount rounded to 2 decimal places, or None."""
    try:
        amount = round(float(raw), 2)
    except (TypeError, ValueError):
        return None
    return amount if amount > 0 else None


def sync_dough_total(user_id):
    """Recompute the total dough (sum of all categories) and its display string."""
    user = users.find_one({'user_id': user_id}, {'dough_categories': 1})
    total = round(sum(c.get('amount', 0.0) for c in user.get('dough_categories', [])), 2)
    users.update_one(
        {'user_id': user_id},
        {'$set': {'dough': total, 'dough_display': format(total, ',.2f')}}
    )


@app.route('/dough', methods=['GET', 'POST'])
def dough_page():
    user_id = session.get('user_id')
    if not user_id:
        return redirect(url_for('login_page'))

    user = users.find_one({'user_id': user_id}, {'_id': 0})
    if not user:
        session.pop('user_id')
        return redirect(url_for('login_page'))

    categories = ensure_dough_categories(user)
    categories_by_id = {c['category_id']: c for c in categories}

    if request.method == 'POST':
        action = request.form.get('action')

        if action == 'add_category':
            name = (request.form.get('category_name') or '').strip()
            if not name:
                flash("Category name is required", "danger")
            elif any(c['name'].lower() == name.lower() for c in categories):
                flash(f"A category named '{name}' already exists", "warning")
            else:
                category = new_dough_category(name)
                users.update_one(
                    {'user_id': user_id},
                    {'$push': {
                        'dough_categories': category,
                        'transactions': {
                            'type': 'dough_category',
                            'description': f"Created dough category: {name}",
                            'amount': 0.0,
                            'amount_display': '0.00',
                            'category_id': category['category_id'],
                            'category_name': name,
                            'created_at': timestamp()
                        }
                    }}
                )
                flash(f"Category '{name}' created", "success")

        elif action in ('increase', 'reduce'):
            amount = parse_amount(request.form.get('amount'))
            category = categories_by_id.get(request.form.get('category_id'))

            if amount is None:
                flash("Enter an amount greater than zero", "danger")
            elif not category:
                flash("Choose a valid category", "danger")
            else:
                category_id = category['category_id']
                transaction = {
                    'type': 'dough',
                    'description': 'Increased Dough' if action == 'increase' else 'Reduced Dough',
                    'amount': amount,
                    'amount_display': format(amount, ',.2f'),
                    'category_id': category_id,
                    'category_name': category['name'],
                    'created_at': timestamp()
                }
                if action == 'increase':
                    result = users.update_one(
                        {'user_id': user_id, 'dough_categories.category_id': category_id},
                        {'$inc': {'dough_categories.$.amount': amount},
                         '$push': {'transactions': transaction}}
                    )
                else:
                    # Only succeeds if the category holds enough funds
                    result = users.update_one(
                        {'user_id': user_id,
                         'dough_categories': {'$elemMatch': {
                             'category_id': category_id, 'amount': {'$gte': amount}}}},
                        {'$inc': {'dough_categories.$.amount': -amount},
                         '$push': {'transactions': transaction}}
                    )

                if result.modified_count:
                    sync_dough_total(user_id)
                    verb = 'Added' if action == 'increase' else 'Removed'
                    prep = 'to' if action == 'increase' else 'from'
                    flash(f"{verb} ₦{format(amount, ',.2f')} {prep} {category['name']}", "success")
                else:
                    flash(f"Insufficient funds in {category['name']}", "danger")

        elif action == 'transfer':
            amount = parse_amount(request.form.get('amount'))
            source = categories_by_id.get(request.form.get('from_category_id'))
            target = categories_by_id.get(request.form.get('to_category_id'))

            if amount is None:
                flash("Enter an amount greater than zero", "danger")
            elif not source or not target:
                flash("Choose valid categories", "danger")
            elif source['category_id'] == target['category_id']:
                flash("Choose two different categories", "warning")
            else:
                result = users.update_one(
                    {'user_id': user_id,
                     'dough_categories': {'$elemMatch': {
                         'category_id': source['category_id'], 'amount': {'$gte': amount}}}},
                    {'$inc': {
                        'dough_categories.$[src].amount': -amount,
                        'dough_categories.$[dst].amount': amount,
                    },
                    '$push': {'transactions': {
                        'type': 'dough_transfer',
                        'description': f"Moved dough from {source['name']} to {target['name']}",
                        'amount': amount,
                        'amount_display': format(amount, ',.2f'),
                        'from_category_id': source['category_id'],
                        'to_category_id': target['category_id'],
                        'created_at': timestamp()
                    }}},
                    array_filters=[
                        {'src.category_id': source['category_id']},
                        {'dst.category_id': target['category_id']},
                    ]
                )
                if result.modified_count:
                    flash(f"Moved ₦{format(amount, ',.2f')} from {source['name']} to {target['name']}", "success")
                else:
                    flash(f"Insufficient funds in {source['name']}", "danger")

        elif action == 'delete_category':
            category = categories_by_id.get(request.form.get('category_id'))
            if not category:
                flash("Category not found", "danger")
            elif category.get('is_default'):
                flash("Spendable Funds can't be deleted", "warning")
            else:
                # Pull the category and fold whatever it held back into Spendable Funds
                current = next(
                    (c for c in users.find_one({'user_id': user_id}, {'dough_categories': 1})['dough_categories']
                     if c['category_id'] == category['category_id']),
                    None
                )
                if current:
                    leftover = round(current.get('amount', 0.0), 2)
                    users.update_one(
                        {'user_id': user_id, 'dough_categories.category_id': SPENDABLE_CATEGORY_ID},
                        {'$inc': {'dough_categories.$.amount': leftover},
                         '$push': {'transactions': {
                             'type': 'dough_category',
                             'description': f"Deleted dough category: {category['name']}"
                                            + (" (balance moved to Spendable Funds)" if leftover else ""),
                             'amount': leftover,
                             'amount_display': format(leftover, ',.2f'),
                             'category_id': category['category_id'],
                             'category_name': category['name'],
                             'created_at': timestamp()
                         }}}
                    )
                    users.update_one(
                        {'user_id': user_id},
                        {'$pull': {'dough_categories': {'category_id': category['category_id']}}}
                    )
                    sync_dough_total(user_id)
                    flash(f"Category '{category['name']}' deleted", "success")

        return redirect(url_for('dough_page'))

    # Spendable Funds first, then the rest in creation order
    categories = sorted(categories, key=lambda c: not c.get('is_default'))
    spendable = sum(c['amount'] for c in categories if c.get('is_default'))
    allocated = sum(c['amount'] for c in categories if not c.get('is_default'))
    user['spendable_display'] = format(spendable, ',.2f')
    user['allocated_display'] = format(allocated, ',.2f')
    user['transactions'] = user.get('transactions', [])[::-1]
    return render_template('dough.html', title='Dough', user=user, categories=categories)


@app.route('/savings', methods=['GET', 'POST'])
def savings_page():
    user_id = session.get('user_id')
    if not user_id:
        return redirect(url_for('login_page'))
    
    user = users.find_one({'user_id': user_id}, {'_id': 0})
    if not user:
        session.pop('user_id')
        return redirect(url_for('login_page'))
    
    if request.method == 'POST':
        action = request.form.get('action')
        
        if action == 'add_goal':
            goal_name = request.form.get('goal_name')
            target_amount_raw = request.form.get('target_amount', '0')
            target_amount = float(target_amount_raw) if target_amount_raw and target_amount_raw.strip() else 0.0
            
            if goal_name:
                goal_id = str(uuid4().hex)
                new_goal = {
                    'goal_id': goal_id,
                    'name': goal_name,
                    'target_amount': target_amount,
                    'current_amount': 0.0,
                    'current_amount_display': '0.00',
                    'created_at': timestamp()
                }
                users.update_one(
                    {'user_id': user_id},
                    {
                        '$push': {
                            'savings': new_goal,
                            'transactions': {
                                'type': 'savings',
                                'description': f"Created savings goal: {goal_name}",
                                'amount': 0.0,
                                'amount_display': '0.00',
                                'goal_id': goal_id,
                                'created_at': timestamp()
                            }
                        }
                    }
                )
                flash(f"Savings goal '{goal_name}' created!", "success")
        
        elif action == 'update_funds':
            goal_id = request.form.get('goal_id')
            amount = float(request.form.get('amount', 0))
            update_type = request.form.get('update_type') # 'deposit' or 'withdraw'
            
            if goal_id and amount > 0:
                savings = user.get('savings', [])
                goal = next((g for g in savings if g['goal_id'] == goal_id), None)
                
                if goal:
                    if update_type == 'withdraw' and goal['current_amount'] < amount:
                        flash("Insufficient funds in this savings goal", "danger")
                    else:
                        inc_amount = amount if update_type == 'deposit' else -amount
                        new_total = goal['current_amount'] + inc_amount
                        
                        description = f"{'Deposited into' if update_type == 'deposit' else 'Withdrew from'} {goal['name']}"
                        
                        users.update_one(
                            {'user_id': user_id, 'savings.goal_id': goal_id},
                            {
                                '$inc': {'savings.$.current_amount': inc_amount},
                                '$set': {'savings.$.current_amount_display': format(new_total, ',.2f')},
                                '$push': {
                                    'transactions': {
                                        'type': 'savings',
                                        'description': description,
                                        'amount': amount,
                                        'amount_display': format(amount, ',.2f'),
                                        'goal_id': goal_id,
                                        'created_at': timestamp()
                                    }
                                }
                            }
                        )
                        flash(f"Successfully {update_type}ed ₦{format(amount, ',.2f')}", "success")

        return redirect(url_for('savings_page'))

    # Calculate total savings for display
    savings_list = user.get('savings', [])
    total_savings = sum(goal.get('current_amount', 0) for goal in savings_list)
    user['total_savings_display'] = format(total_savings, ',.2f')
    
    return render_template('savings.html', title='Savings', user=user, savings=savings_list)


if __name__ == '__main__':
    app.run(debug=True, port=5001, host='0.0.0.0')