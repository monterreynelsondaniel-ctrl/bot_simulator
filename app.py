from flask import Flask, request, jsonify, render_template, redirect, url_for
from models import db, Customer, Order, Picker, Audit
import os
from datetime import datetime

app = Flask(__name__)
BASE_DIR = os.path.abspath(os.path.dirname(__file__))
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///' + os.path.join(BASE_DIR, 'bot_sim.db')
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

db.init_app(app)

# conversación temporal en memoria (por teléfono)
# estructura: {
#   phone: {
#     "state": <string>,
#     "temp_order": [ "Azúcar 1kg", ... ],
#     "started_at": datetime,
#   }
# }
conversation_states = {}

# crear BD si no existe y seed pickers
with app.app_context():
    db.create_all()
    if Picker.query.count() == 0:
        p1 = Picker(nombre="Alexis", disponible=True, telefono="3001111111")
        p2 = Picker(nombre="Esteban", disponible=True, telefono="3002222222")
        db.session.add_all([p1, p2])
        db.session.commit()

# Helpers
def get_state(phone):
    return conversation_states.get(phone, {"state": "start", "temp_order": [], "started_at": datetime.utcnow()})

def set_state(phone, state_dict):
    conversation_states[phone] = state_dict

def reset_state(phone):
    conversation_states.pop(phone, None)

# Home - Bot tester UI
@app.route('/')
def index():
    return render_template("bot_tester.html")

# Webhook simulado (POST JSON)
@app.route('/webhook', methods=['POST', 'OPTIONS'])
def webhook():
    # allow simple OPTIONS checks from client
    if request.method == 'OPTIONS':
        return ("", 204)

    payload = request.get_json() or {}
    origen = payload.get("from")
    texto = (payload.get("text") or "").strip()

    # make sure we have a phone identifier
    phone = origen or 'anon'

    # load current state for phone
    state = get_state(phone)
    current = state.get("state", "start")

    # -- if incoming JSON contains explicit 'register' object, keep previous behavior --
    if payload.get("register"):
        data = payload.get("register")
        # create customer
        customer = Customer(nombre=data.get("nombre"), documento=data.get("documento"),
                            email=data.get("email"), telefono=phone or data.get("telefono"),
                            direccion=data.get("direccion"))
        db.session.add(customer)
        db.session.commit()
        a = Audit(order_id=None, customer_id=customer.id, tipo="registro", contenido=str(data), quien="bot")
        db.session.add(a)
        db.session.commit()
        # reset any convo state
        reset_state(phone)
        return jsonify({"reply": f"Registro completado. Hola {customer.nombre}.", "options": ["1 Iniciar mi pedido", "2 Preguntar otra cosa"]})

    # If user typed a direct EMPEZAR / PEDIDO (old behavior) keep compatibility:
    if texto.upper().startswith("EMPEZAR") or texto.upper().startswith("PEDIDO"):
        nota = texto.partition(" ")[2] or "Pedido via bot - sin detalle"
        # try find customer
        customer = Customer.query.filter_by(telefono=phone).first()
        if not customer:
            customer = Customer(nombre="Cliente temporal", telefono=phone)
            db.session.add(customer)
            db.session.commit()
        order = Order(customer_id=customer.id, nota_cliente=nota, estado="nuevo")
        db.session.add(order)
        db.session.commit()
        a = Audit(order_id=order.id, customer_id=customer.id, tipo="pedido_creado", contenido=nota, quien="bot")
        db.session.add(a)
        db.session.commit()
        reset_state(phone)
        return jsonify({"reply": f"Pedido recibido y enviado a revisión (id {order.id}). Gracias.", "order_id": order.id})

    # normal conversational flow
    # 1) check if customer exists
    customer = Customer.query.filter_by(telefono=phone).first()

    # START: initial message from user
    if current == "start":
        if not customer:
            # ask for registration info
            new_state = {"state": "awaiting_registration", "temp_order": [], "started_at": datetime.utcnow()}
            set_state(phone, new_state)
            return jsonify({"reply": "Hola 👋, bienvenido a Supermercados MyTienda Lomas de lo Bernal.\nPara comenzar, por favor envíame tu Nombre y Documento en el siguiente formato:\nNombre|Documento", "options": []})
        else:
            # known customer -> greet and show options
            new_state = {"state": "awaiting_choice", "temp_order": [], "started_at": datetime.utcnow()}
            set_state(phone, new_state)
            return jsonify({"reply": f"Hola {customer.nombre} 👋. ¿Qué deseas hacer hoy?", "options": ["1 Iniciar mi pedido", "2 Preguntar otra cosa"]})

    # AWAITING REGISTRATION: expect "Nombre|Documento" or similar
    if current == "awaiting_registration":
        # try parsing name and document
        text = texto
        # accept formats: "Nombre|Documento" or "Nombre, Documento" or "Nombre Documento"
        doc = None
        name = None
        if '|' in text:
            parts = [p.strip() for p in text.split('|', 1)]
            name, doc = parts[0], parts[1] if len(parts) > 1 else None
        elif ',' in text:
            parts = [p.strip() for p in text.split(',', 1)]
            name, doc = parts[0], parts[1] if len(parts) > 1 else None
        else:
            # last word might be document if it's numeric
            parts = text.rsplit(' ', 1)
            if len(parts) == 2 and parts[1].isdigit():
                name, doc = parts[0].strip(), parts[1].strip()
            else:
                # cannot parse reliably
                return jsonify({"reply": "No entendí el formato. Por favor envíalo como: Nombre|Documento (ej: Juan Perez|12345678)"}), 200

        # create customer record
        customer = Customer(nombre=name or "Sin nombre", documento=doc or "", telefono=phone)
        db.session.add(customer)
        db.session.commit()
        a = Audit(order_id=None, customer_id=customer.id, tipo="registro", contenido=f"{name}|{doc}", quien="bot")
        db.session.add(a)
        db.session.commit()

        # move to choice
        new_state = {"state": "awaiting_choice", "temp_order": [], "started_at": datetime.utcnow()}
        set_state(phone, new_state)
        return jsonify({"reply": f"Registro completado. Hola {customer.nombre} 👋. ¿Deseas iniciar un pedido o necesitas otra cosa?", "options": ["1 Iniciar mi pedido", "2 Preguntar otra cosa"]})

    # AWAITING CHOICE: expecting '1' or '2'
    if current == "awaiting_choice":
        lower = texto.lower()
        if lower.startswith('1') or 'iniciar' in lower or 'pedido' in lower:
            # start collecting products
            new_state = {"state": "awaiting_product", "temp_order": [], "started_at": datetime.utcnow()}
            set_state(phone, new_state)
            return jsonify({"reply": "Perfecto 🛒. Por favor escribe tu pedido. Puedes enviar cada producto en una línea. Ej: Plátano maduro 2 unidades\nCuando termines elige: 1 Añadir otro producto  2 Confirmar pedido", "options": ["1 Añadir otro producto", "2 Confirmar pedido"]})
        elif lower.startswith('2') or 'pregun' in lower:
            return jsonify({"reply": "Claro, ¿en qué te puedo ayudar? Puedes escribir tu pregunta y te responderé o redirigiré a un agente.", "options": []})
        else:
            return jsonify({"reply": "No entendí la opción. Escribe 1 para iniciar pedido o 2 para otra cosa.", "options": ["1 Iniciar mi pedido", "2 Preguntar otra cosa"]})

    # AWAITING PRODUCT: user must send product line(s)
    if current == "awaiting_product":
        # accept one or multiple product lines
        lines = [ln.strip() for ln in texto.splitlines() if ln.strip()]
        if not lines:
            # maybe user sent a single-line separated by commas
            parts = [p.strip() for p in texto.split(',') if p.strip()]
            if parts:
                lines = parts
        if not lines:
            return jsonify({"reply": "No detecté productos. Escribe el producto y cantidad, por ejemplo: Azúcar 1kg", "options": ["1 Añadir otro producto", "2 Confirmar pedido"]})

        # add to temp_order
        state = get_state(phone)
        state["temp_order"].extend(lines)
        state["state"] = "awaiting_add_or_confirm"
        set_state(phone, state)

        # prepare summary of last added item(s)
        added = "; ".join(lines)
        return jsonify({"reply": f"He agregado: {added}\n¿Deseas añadir otro producto o confirmar tu pedido?", "options": ["1 Añadir otro producto", "2 Confirmar pedido"]})

    # AWAITING_ADD_OR_CONFIRM: expect 1 (add more) or 2 (confirm)
    if current == "awaiting_add_or_confirm":
        lower = texto.lower()
        if lower.startswith('1') or 'añad' in lower or 'otro' in lower:
            state = get_state(phone)
            state["state"] = "awaiting_product"
            set_state(phone, state)
            return jsonify({"reply": "Perfecto — añade el siguiente producto (ej: Leche Alpina 1L).", "options": ["1 Añadir otro producto", "2 Confirmar pedido"]})
        elif lower.startswith('2') or 'confirm' in lower:
            # finalize order: create DB Order
            state = get_state(phone)
            items = state.get("temp_order", [])
            nota = "\n".join(items) if items else "Pedido sin detalle"
            # Ensure customer exists
            customer = Customer.query.filter_by(telefono=phone).first()
            if not customer:
                customer = Customer(nombre="Cliente temporal", telefono=phone)
                db.session.add(customer)
                db.session.commit()
            order = Order(customer_id=customer.id, nota_cliente=nota, estado="nuevo")
            db.session.add(order)
            db.session.commit()
            # audit
            a = Audit(order_id=order.id, customer_id=customer.id, tipo="pedido_creado", contenido=nota, quien="bot")
            db.session.add(a)
            db.session.commit()
            # reset conversation
            reset_state(phone)
            return jsonify({"reply": f"Tu pedido ha sido confirmado. ID: {order.id}. Gracias por comprar con nosotros.", "order_id": order.id})
        else:
            return jsonify({"reply": "No entendí. Escribe 1 para añadir otro producto o 2 para confirmar.", "options": ["1 Añadir otro producto", "2 Confirmar pedido"]})

    # fallback: if state unknown, reset
    reset_state(phone)
    return jsonify({"reply": "Reinicié la conversación. Escribe EMPEZAR para crear un pedido o tu nombre para registrarte.", "options": []})

# UI para enviar mensajes (GET form -> POST JSON)
@app.route('/send_test', methods=['GET', 'POST'])
def send_test():
    if request.method == 'POST':
        origen = request.form.get('from')
        text = request.form.get('text')
        # llamar internamente al webhook
        resp = app.test_client().post("/webhook", json={"from": origen, "text": text})
        return render_template("bot_tester.html", response=resp.get_json(), last_from=origen, last_text=text)
    return redirect(url_for('index'))

# ... el resto de rutas sin cambios (callcenter, assign_picker, picker_view, etc.)

# Call center dashboard
@app.route('/callcenter')
def callcenter_dashboard():
    pedidos = Order.query.filter(Order.estado == "nuevo").order_by(Order.creado_at).all()
    # map pedidos to view-friendly structure (callcenter.html already expects 'orders' variable)
    pedidos_view = []
    for p in pedidos:
        pedidos_view.append({
            "id": p.id,
            "cliente": p.customer.nombre if p.customer else "Sin nombre",
            "telefono": p.customer.telefono if p.customer else "",
            "direccion": p.customer.direccion if p.customer else "",
            "estado": p.estado.capitalize(),
        })
    return render_template("callcenter.html", orders=pedidos_view)

@app.route('/callcenter/confirm/<int:order_id>', methods=['POST'])
def callcenter_confirm(order_id):
    order = Order.query.get_or_404(order_id)
    order.estado = "confirmado_call"
    order.caja_asignada = 6  # ejemplo fijo
    db.session.commit()
    a = Audit(order_id=order.id, customer_id=order.customer_id, tipo="confirmacion_call", contenido="Confirmado por callcenter", quien="callcenter")
    db.session.add(a)
    db.session.commit()
    return jsonify({"ok": True, "order": order.to_dict()})

# Assign picker (simple: pick first available)
@app.route('/callcenter/assign_picker/<int:order_id>', methods=['POST'])
def assign_picker(order_id):
    order = Order.query.get_or_404(order_id)
    picker = Picker.query.filter_by(disponible=True).first()
    if not picker:
        return jsonify({"ok": False, "error": "No picker disponible"}), 400
    order.assigned_picker_id = picker.id
    order.estado = "asignado_picker"
    picker.disponible = False
    db.session.commit()
    a = Audit(order_id=order.id, customer_id=order.customer_id, tipo="assign_picker", contenido=f"Asignado a {picker.nombre}", quien="callcenter")
    db.session.add(a)
    db.session.commit()
    return jsonify({"ok": True, "picker": picker.to_dict(), "order": order.to_dict()})

# Picker view
@app.route('/picker/<int:picker_id>')
def picker_view(picker_id):
    picker = Picker.query.get_or_404(picker_id)
    orders = Order.query.filter_by(assigned_picker_id=picker.id).all()
    return render_template("picker.html", picker=picker, orders=orders)

@app.route('/picker/<int:picker_id>/pickup/<int:order_id>', methods=['POST'])
def picker_pickup(picker_id, order_id):
    order = Order.query.get_or_404(order_id)
    if order.assigned_picker_id != picker_id:
        return jsonify({"ok": False, "error": "Order not assigned to this picker"}), 400
    order.estado = "recogido_picker"
    db.session.commit()
    return jsonify({"ok": True})

@app.route('/order/<int:order_id>/print')
def order_print(order_id):
    order = Order.query.get_or_404(order_id)
    # pass assigned_picker for comanda template convenience
    assigned_picker = None
    if order.assigned_picker_id:
        assigned_picker = Picker.query.get(order.assigned_picker_id)
    return render_template("comanda.html", order=order, assigned_picker=assigned_picker)

# View all orders (admin)
@app.route('/orders')
def view_orders():
    orders = Order.query.order_by(Order.creado_at.desc()).all()
    return jsonify([o.to_dict() for o in orders])

if __name__ == '__main__':
    app.run(debug=True)