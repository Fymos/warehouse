import aiosqlite

class WarehouseDB:
    def __init__(self, db_path="warehouse.db"):
        self.db_path = db_path

    async def init_db(self):
        async with aiosqlite.connect(self.db_path) as db:
            # Таблица остатков (Справочник/Регистр остатков)
            await db.execute('''
                CREATE TABLE IF NOT EXISTS products (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT UNIQUE,
                    price REAL,
                    quantity INTEGER
                )
            ''')
            # Таблица истории продаж (Журнал документов/Регистр продаж)
            await db.execute('''
                CREATE TABLE IF NOT EXISTS sales_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    product_name TEXT,
                    quantity INTEGER,
                    price REAL,
                    total_sum REAL,
                    sale_date DATETIME DEFAULT (datetime('now', 'localtime'))
                )
            ''')
            await db.commit()

    async def add_or_update_product(self, name: str, price: float, quantity: int):
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute('''
                INSERT INTO products (name, price, quantity)
                VALUES (?, ?, ?)
                ON CONFLICT(name) DO UPDATE SET
                    price = excluded.price,
                    quantity = quantity + excluded.quantity
            ''', (name, price, quantity))
            await db.commit()

    async def get_all_products(self):
        async with aiosqlite.connect(self.db_path) as db:
            async with db.execute('SELECT id, name, price, quantity FROM products') as cursor:
                return await cursor.fetchall()

    async def get_product_by_name(self, name: str):
        async with aiosqlite.connect(self.db_path) as db:
            async with db.execute('SELECT id, name, price, quantity FROM products WHERE name = ?', (name,)) as cursor:
                return await cursor.fetchone()

    async def sell_product(self, name: str, sell_quantity: int) -> tuple[bool, str]:
        async with aiosqlite.connect(self.db_path) as db:
            # Получаем текущие остатки и цену
            cursor = await db.execute('SELECT quantity, price FROM products WHERE name = ?', (name,))
            row = await cursor.fetchone()

            if not row:
                return False, "❌ Товар не найден."

            current_quantity, price = row[0], row[1]
            if current_quantity < sell_quantity:
                return False, f"❌ Недостаточно товара. В наличии: {current_quantity} шт."

            new_quantity = current_quantity - sell_quantity
            total_sum = price * sell_quantity
            
            # Шаг 1: Обновляем остатки
            await db.execute('UPDATE products SET quantity = ? WHERE name = ?', (new_quantity, name))
            
            # Шаг 2: Записываем в историю продаж
            await db.execute('''
                INSERT INTO sales_history (product_name, quantity, price, total_sum)
                VALUES (?, ?, ?, ?)
            ''', (name, sell_quantity, price, total_sum))
            
            await db.commit()
            return True, f"✅ Продано {sell_quantity} шт. на сумму {total_sum} сум.\nОстаток: {new_quantity} шт."

    async def get_sales_history(self, limit=10):
        """Возвращает последние продажи."""
        async with aiosqlite.connect(self.db_path) as db:
            async with db.execute('''
                SELECT product_name, quantity, price, total_sum, sale_date 
                FROM sales_history 
                ORDER BY sale_date DESC LIMIT ?
            ''', (limit,)) as cursor:
                return await cursor.fetchall()