from django.contrib import admin
from .models import Payment, Order, OrderProduct

class OrderAdmin(admin.ModelAdmin):
    list_display = ["id"]

admin.site.register(Payment)
admin.site.register(Order, OrderAdmin)
admin.site.register(OrderProduct)

