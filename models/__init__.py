from flask_sqlalchemy import SQLAlchemy

db = SQLAlchemy()

class Customer(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    nombre = db.Column(db.String(100))
    documento = db.Column(db.String(50))
    telefono = db.Column(db.String(50))
    email = db.Column(db.String(120))
    direccion = db.Column(db.String(200))

class Order(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    customer_id = db.Column(db.Integer, db.ForeignKey('customer.id'))
    nota_cliente = db.Column(db.String(200))
    estado = db.Column(db.String(50), default='pendiente')
    creado_at = db.Column(db.DateTime, server_default=db.func.now())

class Picker(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    nombre = db.Column(db.String(100))
    telefono = db.Column(db.String(50))

class Audit(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    evento = db.Column(db.String(200))
    fecha = db.Column(db.DateTime, server_default=db.func.now())