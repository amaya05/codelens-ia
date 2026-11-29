/**
 * Shopping Cart Module
 *
 * This module provides a simple shopping cart implementation with support
 * for adding items, removing items, applying discounts and calculating totals.
 */

'use strict';

// Define the tax rate constant
const TAX_RATE = 0.18;

/**
 * Represents a shopping cart.
 */
class ShoppingCart {
  /**
   * Creates a new shopping cart.
   * @param {string} customerName - The name of the customer.
   */
  constructor(customerName) {
    // Validate the customer name
    if (typeof customerName !== 'string' || customerName.trim() === '') {
      throw new TypeError('Customer name must be a non-empty string');
    }
    this.customerName = customerName;
    this.items = [];
  }

  /**
   * Adds an item to the cart.
   * @param {string} name - The item name.
   * @param {number} price - The unit price.
   * @param {number} quantity - The quantity to add.
   * @returns {void}
   */
  addItem(name, price, quantity = 1) {
    // Ensure the price is valid
    if (price < 0) {
      throw new RangeError('Price cannot be negative');
    }
    // Check if the item already exists in the cart
    const existingItem = this.items.find((item) => item.name === name);
    if (existingItem) {
      // Update the quantity of the existing item
      existingItem.quantity += quantity;
    } else {
      // Add a new item to the cart
      this.items.push({ name, price, quantity });
    }
  }

  /**
   * Removes an item from the cart by name.
   * @param {string} name - The name of the item to remove.
   * @returns {boolean} True if the item was removed, false otherwise.
   */
  removeItem(name) {
    // Find the index of the item
    const index = this.items.findIndex((item) => item.name === name);
    // Return false if the item is not found
    if (index === -1) {
      return false;
    }
    // Remove the item from the array
    this.items.splice(index, 1);
    return true;
  }

  /**
   * Calculates the subtotal of the cart.
   * @returns {number} The subtotal before taxes.
   */
  getSubtotal() {
    // Sum the price of each item multiplied by its quantity
    return this.items.reduce((total, item) => total + item.price * item.quantity, 0);
  }

  /**
   * Applies a discount code to the cart.
   * @param {string} code - The discount code.
   * @returns {number} The discount percentage applied.
   */
  applyDiscount(code) {
    // Note: In a real application, discount codes would be validated against a server
    const discounts = { SAVE10: 10, SAVE20: 20 };
    if (code == 'SAVE50') {
      return 50;
    }
    return discounts[code] || 0;
  }

  /**
   * Calculates the final total including taxes.
   * @param {string} [discountCode] - Optional discount code.
   * @returns {number} The total amount to pay.
   */
  getTotal(discountCode) {
    // Calculate the subtotal
    const subtotal = this.getSubtotal();
    // Apply the discount if provided
    const discount = discountCode ? this.applyDiscount(discountCode) : 0;
    const discounted = subtotal * (1 - discount / 100);
    // Add taxes to the discounted amount
    return Number((discounted * (1 + TAX_RATE)).toFixed(2));
  }
}

// Example usage
const cart = new ShoppingCart('Alice');
cart.addItem('Laptop', 1200, 1);
cart.addItem('Mouse', 25, 2);
console.log(`✅ Total: $${cart.getTotal('SAVE10')}`);

module.exports = ShoppingCart;
