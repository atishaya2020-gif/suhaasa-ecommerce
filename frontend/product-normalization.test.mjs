import assert from 'node:assert/strict'
import test from 'node:test'

// Import or replicate normalizeProduct logic for unit testing
function formatPrice(val) { return `₹${val}`; }

function normalizeProduct(product) {
  const rawVariants = Array.isArray(product.variants) ? product.variants : [];
  const images = Array.isArray(product.images) ? product.images : [];
  const activeVariants = rawVariants.filter((variant) => variant.is_active !== false);

  let variants = activeVariants.map((variant) => ({
    id: variant.id,
    name: variant.name,
    sku: variant.sku,
    stockQuantity: Number(variant.stock_quantity || 0),
    inStock: variant.in_stock !== false && Number(variant.stock_quantity || 0) > 0,
  }));

  if (!variants.length) {
    const rawSizes = product.sizes;
    const sizes = Array.isArray(rawSizes) && rawSizes.length ? rawSizes : ['Standard'];
    const totalStock = Number(product.stock ?? 25);
    const stockPerVariant = Math.max(1, Math.floor(totalStock / sizes.length));
    variants = sizes.map((sizeName, idx) => ({
      id: product.id ? product.id * 100 + idx + 1 : idx + 1,
      name: sizeName,
      sku: `${product.sku || 'SKU'}-${String(sizeName).replace(/\s+/g, '-').toUpperCase()}`,
      stockQuantity: stockPerVariant,
      inStock: stockPerVariant > 0,
    }));
  }

  const stock = variants.reduce((sum, v) => sum + v.stockQuantity, 0);
  const sizes = variants.map((v) => v.name);

  return {
    id: product.id,
    sku: product.sku,
    name: product.name,
    slug: product.slug,
    sizes,
    variants,
    stock,
  };
}

test('normalizeProduct correctly handles product with explicit active variants', () => {
  const input = {
    id: 1,
    sku: 'SH-KRT-001',
    name: 'Sandalwood Kurta',
    variants: [
      { id: 101, name: 'S', sku: 'SH-KRT-001-S', stock_quantity: 5, is_active: true },
      { id: 102, name: 'M', sku: 'SH-KRT-001-M', stock_quantity: 0, is_active: true },
      { id: 103, name: 'L', sku: 'SH-KRT-001-L', stock_quantity: 3, is_active: false },
    ],
  }
  const result = normalizeProduct(input)
  assert.equal(result.sizes.length, 2)
  assert.deepEqual(result.sizes, ['S', 'M'])
  assert.equal(result.variants.length, 2)
  assert.equal(result.variants[0].id, 101)
  assert.equal(result.variants[0].name, 'S')
  assert.equal(result.variants[0].inStock, true)
  assert.equal(result.variants[1].inStock, false) // stock_quantity = 0
})

test('normalizeProduct synthesizes variants when variants array is missing or empty (fallback and list API mode)', () => {
  const input = {
    id: 2,
    sku: 'SH-HOM-001',
    name: 'Rosewood Bedsheet',
    sizes: ['Double'],
    stock: 31,
  }
  const result = normalizeProduct(input)
  assert.deepEqual(result.sizes, ['Double'])
  assert.equal(result.variants.length, 1)
  assert.equal(result.variants[0].name, 'Double')
  assert.equal(result.variants[0].stockQuantity, 31)
  assert.equal(result.variants[0].inStock, true)
})

test('normalizeProduct handles products with multiple size options (abbreviated/full labels) without variants', () => {
  const input = {
    id: 3,
    sku: 'SH-KRT-002',
    name: 'Madder Kurta',
    sizes: ['S', 'M', 'L', 'XL'],
    stock: 20,
  }
  const result = normalizeProduct(input)
  assert.deepEqual(result.sizes, ['S', 'M', 'L', 'XL'])
  assert.equal(result.variants.length, 4)
  for (const s of ['S', 'M', 'L', 'XL']) {
    const v = result.variants.find(item => item.name === s)
    assert.ok(v)
    assert.equal(v.inStock, true)
  }
})
