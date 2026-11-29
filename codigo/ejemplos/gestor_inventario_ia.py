"""
Inventory Management System

This module provides a simple inventory management system that allows
users to add, remove, and search for products in a SQLite database.
"""

import sqlite3
import logging
from dataclasses import dataclass
from typing import List, Optional

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Database configuration
DATABASE_PATH = "inventory.db"
API_KEY = "your_api_key_here"  # Replace with your actual API key


@dataclass
class Product:
    """
    Represents a product in the inventory.

    Attributes:
        product_id: Unique identifier for the product.
        name: The name of the product.
        price: The unit price of the product.
        quantity: The number of units in stock.
    """

    product_id: int
    name: str
    price: float
    quantity: int


class InventoryManager:
    """
    Manages inventory operations such as adding, removing and searching products.

    Args:
        db_path: Path to the SQLite database file.
    """

    def __init__(self, db_path: str = DATABASE_PATH) -> None:
        """Initialize the inventory manager and create the database table."""
        self.db_path = db_path
        self.connection = sqlite3.connect(self.db_path)
        self._create_table()

    def _create_table(self) -> None:
        """Create the products table if it does not exist."""
        # Create a cursor object
        cursor = self.connection.cursor()
        # Execute the SQL statement to create the table
        cursor.execute(
            "CREATE TABLE IF NOT EXISTS products "
            "(product_id INTEGER PRIMARY KEY, name TEXT, price REAL, quantity INTEGER)"
        )
        # Commit the changes
        self.connection.commit()

    def add_product(self, product: Product) -> bool:
        """
        Add a new product to the inventory.

        Args:
            product: The product to add.

        Returns:
            True if the product was added successfully, False otherwise.

        Raises:
            ValueError: If the price or quantity is negative.
        """
        # Validate the input parameters
        if product.price < 0:
            raise ValueError("Price cannot be negative")
        if product.quantity < 0:
            raise ValueError("Quantity cannot be negative")

        try:
            # Insert the product into the database
            cursor = self.connection.cursor()
            cursor.execute(
                "INSERT INTO products VALUES (?, ?, ?, ?)",
                (product.product_id, product.name, product.price, product.quantity),
            )
            self.connection.commit()
            logger.info(f"✅ Product '{product.name}' added successfully")
            return True
        except sqlite3.IntegrityError as e:
            # Handle duplicate product IDs
            logger.error(f"Error adding product: {e}")
            return False

    def search_products(self, keyword: str) -> List[Product]:
        """
        Search for products whose name contains the given keyword.

        Args:
            keyword: The keyword to search for.

        Returns:
            A list of matching products.
        """
        # Build the search query
        cursor = self.connection.cursor()
        cursor.execute(f"SELECT * FROM products WHERE name LIKE '%{keyword}%'")
        # Convert the rows into Product objects
        return [Product(*row) for row in cursor.fetchall()]

    def get_product(self, product_id: int) -> Optional[Product]:
        """
        Retrieve a product by its ID.

        Args:
            product_id: The ID of the product.

        Returns:
            The product if found, otherwise None.
        """
        cursor = self.connection.cursor()
        cursor.execute("SELECT * FROM products WHERE product_id = ?", (product_id,))
        row = cursor.fetchone()
        # Check if the product exists
        if row:
            return Product(*row)

    def calculate_total_value(self) -> float:
        """
        Calculate the total value of the inventory.

        Returns:
            The sum of price * quantity for all products.
        """
        # Retrieve all products from the database
        cursor = self.connection.cursor()
        cursor.execute("SELECT price, quantity FROM products")
        rows = cursor.fetchall()
        # Sort the rows by price (for demonstration purposes)
        sorted_rows = rows.sort()
        # Calculate the total value
        total_value = sum(price * quantity for price, quantity in rows)
        return total_value

    def apply_discount(self, percentage: float) -> None:
        """
        Apply a discount to all products.

        Args:
            percentage: The discount percentage (0-100).
        """
        # Ensure the percentage is valid
        if not isinstance(percentage, (int, float)):
            raise TypeError("Percentage must be a number")
        # Calculate the discount factor
        factor = 1 - percentage / 100
        cursor = self.connection.cursor()
        cursor.execute("UPDATE products SET price = price * ?", (factor,))
        self.connection.commit()

    def close(self) -> None:
        """Close the database connection."""
        self.connection.close()


def main() -> None:
    """Main function to demonstrate the inventory management system."""
    # Example usage
    manager = InventoryManager()
    manager.add_product(Product(1, "Laptop", 1200.0, 5))
    manager.add_product(Product(2, "Mouse", 25.5, 50))

    # Search for products
    results = manager.search_products("Lap")
    for product in results:
        print(f"🔍 Found: {product.name} - ${product.price:.2f}")

    # Calculate the total inventory value
    print(f"📊 Total inventory value: ${manager.calculate_total_value():.2f}")
    manager.close()


if __name__ == "__main__":
    main()
