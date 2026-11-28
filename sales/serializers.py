from django.db import transaction
from rest_framework import serializers
from .models import Customer, SaleOrder, SaleOrderItem, Invoice


class CustomerSerializer(serializers.ModelSerializer):
    """
    Serializer for Customer model
    """
    orders_count = serializers.SerializerMethodField()

    class Meta:
        model = Customer
        fields = [
            'id', 'name', 'email', 'phone', 'address', 'is_active',
            'orders_count', 'created_at', 'updated_at'
        ]
        read_only_fields = ['id', 'created_at', 'updated_at']

    def get_orders_count(self, obj):
        return obj.orders.count()


class SaleOrderItemSerializer(serializers.ModelSerializer):
    """
    Serializer for SaleOrderItem model (also used to add lines via /order-items/).
    """
    product_name = serializers.ReadOnlyField(source='product.name')
    product_sku = serializers.ReadOnlyField(source='product.sku')

    class Meta:
        model = SaleOrderItem
        fields = [
            'id', 'order', 'product', 'product_name', 'product_sku', 'quantity',
            'unit_price', 'total_price', 'created_at'
        ]
        read_only_fields = ['id', 'total_price', 'created_at']

    def validate_quantity(self, value):
        if value < 1:
            raise serializers.ValidationError('Quantity must be at least 1.')
        return value

    def validate_unit_price(self, value):
        # Coerce string/number so qty * unit_price never repeats a str
        from decimal import Decimal, InvalidOperation
        try:
            return value if isinstance(value, Decimal) else Decimal(str(value))
        except (InvalidOperation, TypeError, ValueError):
            raise serializers.ValidationError('Unit price must be a valid number.')


class SaleOrderItemCreateSerializer(serializers.Serializer):
    """
    Typed payload for sale order line items.
    Coerces unit_price from string/number to Decimal (avoids qty * str bug).
    """
    product = serializers.IntegerField()
    quantity = serializers.IntegerField(min_value=1)
    unit_price = serializers.DecimalField(max_digits=10, decimal_places=2)


class SaleOrderSerializer(serializers.ModelSerializer):
    """
    Serializer for SaleOrder model
    """
    customer = CustomerSerializer(read_only=True)
    customer_id = serializers.IntegerField()
    items = SaleOrderItemSerializer(many=True, read_only=True)
    created_by_name = serializers.ReadOnlyField(source='created_by.full_name')
    status_display = serializers.ReadOnlyField(source='get_status_display')

    class Meta:
        model = SaleOrder
        fields = [
            'id', 'order_number', 'customer', 'customer_id', 'status', 'status_display',
            'order_date', 'delivery_date', 'subtotal', 'tax_amount', 'total_amount',
            'notes', 'items', 'created_by_name', 'created_at', 'updated_at'
        ]
        read_only_fields = [
            'id', 'order_number', 'subtotal', 'tax_amount', 'total_amount',
            'created_at', 'updated_at', 'created_by_name'
        ]


class SaleOrderCreateSerializer(serializers.ModelSerializer):
    """
    Serializer for creating sale orders with items
    """
    customer_id = serializers.IntegerField(required=False)
    # Alias accepted by students/Swagger clients that send "customer" instead of customer_id
    customer = serializers.IntegerField(required=False, write_only=True)
    items = SaleOrderItemCreateSerializer(many=True)

    class Meta:
        model = SaleOrder
        fields = [
            'id', 'customer_id', 'customer', 'order_date', 'delivery_date', 'notes', 'items'
        ]
        read_only_fields = ['id']

    def validate_items(self, value):
        if not value:
            raise serializers.ValidationError('At least one item is required.')
        return value

    def validate(self, attrs):
        customer_id = attrs.get('customer_id')
        customer = attrs.pop('customer', None)
        if customer_id is None and customer is not None:
            attrs['customer_id'] = customer
        elif customer_id is None and customer is None:
            raise serializers.ValidationError(
                {'customer_id': 'This field is required.'}
            )
        if not Customer.objects.filter(pk=attrs['customer_id']).exists():
            raise serializers.ValidationError(
                {'customer_id': 'Customer not found.'}
            )
        return attrs

    def create(self, validated_data):
        items_data = validated_data.pop('items')
        customer_id = validated_data.pop('customer_id')

        with transaction.atomic():
            sale_order = SaleOrder.objects.create(
                customer_id=customer_id,
                created_by=self.context['request'].user,
                **validated_data
            )

            for item_data in items_data:
                SaleOrderItem.objects.create(
                    order=sale_order,
                    product_id=item_data['product'],
                    quantity=item_data['quantity'],
                    unit_price=item_data['unit_price'],
                )

        return sale_order

    def to_representation(self, instance):
        return SaleOrderSerializer(instance, context=self.context).data


class InvoiceSerializer(serializers.ModelSerializer):
    """
    Serializer for Invoice model
    """
    sale_order_number = serializers.ReadOnlyField(source='sale_order.order_number')
    customer_name = serializers.ReadOnlyField(source='sale_order.customer.name')
    balance = serializers.ReadOnlyField()
    status_display = serializers.ReadOnlyField(source='get_status_display')

    class Meta:
        model = Invoice
        fields = [
            'id', 'invoice_number', 'sale_order', 'sale_order_number',
            'customer_name', 'invoice_date', 'due_date', 'amount',
            'paid_amount', 'balance', 'status', 'status_display',
            'created_at', 'updated_at'
        ]
        read_only_fields = [
            'id', 'invoice_number', 'created_at', 'updated_at'
        ]


class InvoiceCreateSerializer(serializers.ModelSerializer):
    """
    Serializer for creating invoices
    """
    sale_order_id = serializers.IntegerField()

    class Meta:
        model = Invoice
        fields = ['sale_order_id', 'invoice_date', 'due_date']

    def create(self, validated_data):
        sale_order_id = validated_data.pop('sale_order_id')
        sale_order = SaleOrder.objects.get(id=sale_order_id)

        return Invoice.objects.create(
            sale_order=sale_order,
            amount=sale_order.total_amount,
            **validated_data
        )

    def to_representation(self, instance):
        return InvoiceSerializer(instance, context=self.context).data
