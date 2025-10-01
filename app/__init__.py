from .routes import main_bp, auth_bp, breweries_bp, tours_bp, bookings_bp, payments_bp, admin_bp

app.register_blueprint(main_bp)
app.register_blueprint(auth_bp, url_prefix="/auth")
app.register_blueprint(breweries_bp, url_prefix="/breweries")
app.register_blueprint(tours_bp, url_prefix="/tours")
app.register_blueprint(bookings_bp, url_prefix="/bookings")
app.register_blueprint(payments_bp, url_prefix="/payments")
app.register_blueprint(admin_bp, url_prefix="/admin")
