from decimal import Decimal

from django.db import migrations


NO_DELIVERY = {"Hamburguesas": {"Big Cheddar", "Champibacon Cheddar", "Sweet Cheddar", "Blue Cheddar"}}

MENU = {
    "Hamburguesas": [
        ("Krueger Bacon Crispy", 29800, "Doble carne a la parrilla (300 gr), patacón en trozos, sobre cama de lechuga, cebolla caramelizada, guacamole, maduro caramelizado, abundante queso fundido, crocante quesillo artesanal, coronada con tocineta crispy."),
        ("Reburger", 26500, "Doble carne jugosa a la parrilla (300 gr), cebolla caramelizada, doble porción de abundante queso fundido, vegetales."),
        ("Porky", 26500, "150 gr de jugoso blend de cerdo a la parrilla, desmechado de cerdo en salsa BBQ, anillos de cebolla, abundante queso fundido, corona de chicharrón en salsa BBQ, vegetales."),
        ("Krueger", 27500, "Doble carne a la parrilla (300 gr), patacón en trozos, sobre cama de lechuga, cebolla caramelizada, guacamole, abundante queso fundido, acompañado de mini pinchos de maduro caramelizado y cubos de queso crocante."),
        ("Texas Burger", 27500, "150 gr de jugoso blend de carne a la parrilla, montada con costilla de cerdo deshuesada caramelizada con panela y maracuyá, abundante queso fundido, coronada con cebolla caramelizada, lechuga."),
        ("Tropical Pork", 27500, "La burger del Máster. 150 gr de jugoso blend de carne a la parrilla, pan artesanal sellado en mantequilla, trozos de maduro caramelizados en mermelada de Cholupa, Pulled Pork, abundante queso fundido, crocante quesillo artesanal, cebolla crispy, lechuga fresca."),
        ("Burger", 15800, "150 gr de jugoso blend de carne a la parrilla, cebolla caramelizada, abundante queso fundido, vegetales."),
        ("Burger Bacon", 18300, "150 gr de jugoso blend de carnes a la parrilla, cebolla caramelizada, abundante queso fundido, coronado con crocante tocineta, vegetales."),
        ("Blue Cheese", 19300, "150 gr de jugoso blend de carnes a la parrilla, trozos de maduro caramelizados, cubierto en cremoso queso azul, abundante queso fundido, vegetales."),
        ("Criolla", 18500, "150 gr de jugoso blend de carne a la parrilla, chimichurri, cebolla caramelizada, tocineta, huevo frito, tajada de maduro, abundante queso fundido, vegetales."),
        ("Burger Patakolo", 19500, "150 gr de jugoso blend de carne a la parrilla, pollo desmechado en salsa de Patakolo, maduro y piña caramelizado, chicharrón, papa chip, abundante queso fundido, vegetales."),
        ("Melosa", 19900, "150 gr de jugoso blend de carne a la parrilla, crocante quesillo artesanal, tocineta a la parrilla, maduro caramelizado, abundante queso fundido, vegetales."),
        ("Pulled Pork", 19500, "150 gr de jugoso blend de carne a la parrilla, Pulled Pork ahumado en sus jugos, cebolla caramelizada, abundante queso fundido, vegetales."),
        ("Gaucha", 25500, "150 gr de jugoso blend de carne a la parrilla, tomate confitado, lámina de chorizo antioqueño en salsa ranchera, abundante queso fundido, vegetales."),
        ("Big Cheddar", 27500, "Jugosa burger artesanal con abundante queso fundido y vegetales, presentada sobre una sedosa crema de queso cheddar, crocante porción de papa francesa."),
        ("Champibacon Cheddar", 27500, "Jugosa burger artesanal con abundante queso fundido y vegetales, servida sobre una deliciosa y sedosa crema de queso cheddar, acompañada con láminas de champiñones, crujiente tocineta ahumada, crocante porción de papa francesa."),
        ("Sweet Cheddar", 27500, "Jugosa burger artesanal con abundante queso fundido y vegetales, presentada sobre un delicioso espejo de queso cheddar cremoso fusionado con sabor a piña colada, trozos de piña caramelizada, crocante porción de papa francesa."),
        ("Blue Cheddar", 27500, "Jugosa burger artesanal con abundante queso fundido y vegetales, sobre una sedosa crema de queso cheddar, enriquecida con queso azul, crocante porción de papa francesa."),
    ],
    "Perros calientes": [
        ("Clásico de clásicos (Zenú)", 15900, "Pan al vapor, salchicha americana Zenú, salsas, cebolla roja brunoise, salsa de tomate, piña caramelizada, queso fundido, crocante papa chip, mermelada de piña."),
        ("Clásico de clásicos (Koller)", 19500, "Pan al vapor, salchicha alemana celofán Koller, salsas, cebolla roja brunoise, salsa de tomate, piña caramelizada, queso fundido, crocante papa chip, mermelada de piña."),
        ("Cheesedog (Zenú)", 18900, "Pan al vapor, salchicha americana Zenú, base de queso fundido, cebolla brunoise, salsa de tomate, tocineta parrillada, crocante quesillo artesanal, mermelada de piña."),
        ("Cheesedog (Koller)", 22500, "Pan al vapor, salchicha alemana celofán Koller, base de queso fundido, cebolla brunoise, salsa de tomate, tocineta parrillada, crocante quesillo artesanal, mermelada de piña."),
        ("Super Dog (Zenú)", 17900, "Pan al vapor, salchicha americana Zenú, salsas, julianas de lomito y pechuga a la parrilla, maduro caramelizado, chimichurri, abundante queso fundido, crocante papa chip, mermelada de piña."),
        ("Super Dog (Koller)", 22500, "Pan al vapor, salchicha alemana celofán Koller, salsas, julianas de lomito y pechuga a la parrilla, maduro caramelizado, chimichurri, abundante queso fundido, crocante papa chip, mermelada de piña."),
        ("Trío Brutal", 18300, "Combo x3 unidades de mini hot dogs. Pulled Pork: salchicha Zenú, Pulled Pork en sus jugos, salsa de tomate, maduro caramelizado, queso fundido y papa chip. Bacon: salchicha Zenú, crocante tocineta, chimichurri grill, queso fundido y papa chip. Hawaiano: salchicha Zenú, salsa de tomate, piña caramelizada, queso fundido y papa chip."),
    ],
    "Amantes del picante": [
        ("Burger Chili", 26500, "Jugoso blend de carnes a la parrilla, chili de carne picante, abundante queso fundido, acompañada de crocantes nachos y guacamole, vegetales."),
        ("Burger Jalisco", 18500, "Jugoso blend de carne a la parrilla, cebolla parrillada, guacamole, jalapeños en salsa picante, nachos, abundante queso fundido, vegetales."),
        ("Chili Dog Supremo (Zenú)", 18900, "Pan al vapor, salchicha americana Zenú, salsas, chili de carne picante, queso fundido, crocantes nachos."),
        ("Chili Dog Supremo (Koller)", 24500, "Pan al vapor, salchicha alemana celofán Koller, salsas, chili de carne picante, queso fundido, crocantes nachos."),
    ],
    "Papas premium": [
        ("Suprema", 25500, "Cama de papa francesa, cubierta de abundante queso fundido, coronada con Pulled Pork, salsa de ajo."),
        ("Chicken Ranch", 28500, "Cama de papa francesa, cubierta de abundante queso fundido, julianas de pollo crispy, salchicha Ranchera, cremosa salsa ahumada."),
        ("Papas Bacon & Cheddar", 25500, "Papas francesas crocantes sobre espejo de queso cheddar cremoso coronada con tocineta crocante."),
    ],
    "Otras especialidades": [
        ("Panceta Carnuda Crocante", 25000, "Trozos de panceta crocante, acompañados con patacón y guacamole."),
        ("Mazorcada", 32000, "Maíz tierno, trozos de lomito y pechuga a la parrilla, maduro caramelizado, salsa de la casa, abundante queso fundido, nachos, crocante papa chips."),
        ("Maduro Pull Pork", 18500, "Plátano maduro relleno de Pulled Pork en sus jugos, queso fundido, bañado en mermelada de tocineta en reducción de Baileys, crema de leche."),
        ("Maduro Cheese", 16000, "Plátano maduro relleno de abundante queso fundido, bañado en crema de leche."),
        ("Churrasco Madurado", 55000, "Corte Premium madurado del lomo ancho, chimichurri, cascos de papas."),
        ("Casquitos de Papa", 5000, "Acompañados de salsa de ajo."),
        ("Crocante Papa Francesa", 5000, "Acompañadas de salsa de ajo."),
        ("Las Poderosas", 25500, "Cama de papa francesa, cubierta de abundante queso fundido, coronado con chili de carne picante, crocante quesillo artesanal."),
    ],
    "Menú infantil": [
        ("Cajita Feliz", 28500, "Papa francesa, carita feliz, mix de salchichas, nuggets de pollo, salsa y miel en sobre, gomitas Trululu, postre de brownie con helado."),
    ],
    "Bebidas": [
        ("Cool Drink", 6000, "Bebida con gas, saborizada, endulzada con stevia. Sabores: manzana verde, granada, mangostino, maracuyá, kiwi."),
        ("Lulada", 12000, ""),
        ("Malteada de vainilla", 15000, ""),
        ("Limonada de coco", 12000, ""),
        ("Limonada natural", 8000, ""),
        ("Gaseosa", 5000, ""),
        ("Botella de agua", 5000, ""),
        ("Cerveza Club Colombia", 6000, ""),
        ("Cerveza Águila", 5000, ""),
    ],
}

NO_DELIVERY["Papas premium"] = {"Suprema", "Chicken Ranch", "Papas Bacon & Cheddar"}


def load_menu(apps, schema_editor):
    Category = apps.get_model("menu", "Category")
    Product = apps.get_model("menu", "Product")
    database = schema_editor.connection.alias
    for category_name, products in MENU.items():
        category, _ = Category.objects.using(database).get_or_create(name=category_name)
        for name, price, description in products:
            Product.objects.using(database).get_or_create(
                category=category,
                name=name,
                defaults={
                    "price": Decimal(price),
                    "description": description,
                    "image": "",
                    "delivery_available": name not in NO_DELIVERY.get(category_name, set()),
                },
            )


class Migration(migrations.Migration):
    dependencies = [("menu", "0005_product_delivery_available")]
    operations = [migrations.RunPython(load_menu, migrations.RunPython.noop)]
