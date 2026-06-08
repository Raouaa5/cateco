<?php
/**
 * ML Products Metadata Generator for FAISS Embeddings
 * ──────────────────────────────────────────────────────────────
 * Output : api/faiss_index/products_metadata.json
 *
 * Extracts product id, name, slug, description, taxons, image_url, price.
 */

$pdo = new PDO(
    'mysql:host=mysql;port=3306;dbname=sylius;charset=utf8mb4',
    'sylius', 'sylius',
    [PDO::ATTR_ERRMODE => PDO::ERRMODE_EXCEPTION]
);

// ──────────────────────────────────────────────────────────────
// 1. Fetch Products Core
// ──────────────────────────────────────────────────────────────
$sql = "
    SELECT 
        p.id AS product_id, 
        pt.name, 
        pt.slug, 
        pt.description,
        (
            SELECT path FROM sylius_product_image i WHERE i.owner_id = p.id LIMIT 1
        ) as image_path
    FROM sylius_product p
    JOIN sylius_product_translation pt ON pt.translatable_id = p.id
    WHERE pt.locale = 'fr_FR' AND p.enabled = 1
";

$products = $pdo->query($sql)->fetchAll(PDO::FETCH_ASSOC);

$productDict = [];
foreach ($products as $p) {
    $productDict[$p['product_id']] = [
        'product_id' => (int)$p['product_id'],
        'name' => $p['name'],
        'slug' => $p['slug'],
        'description' => strip_tags($p['description']),
        'image_url' => $p['image_path'] ? '/media/image/' . $p['image_path'] : null,
        'taxons' => [],
        'price' => null
    ];
}

// ──────────────────────────────────────────────────────────────
// 2. Fetch Taxons (Including Parent Ancestors)
// ──────────────────────────────────────────────────────────────
$allTaxonsSql = "
    SELECT t.id, t.parent_id, tt.name
    FROM sylius_taxon t
    JOIN sylius_taxon_translation tt ON tt.translatable_id = t.id
    WHERE tt.locale = 'fr_FR'
";
$allTaxons = $pdo->query($allTaxonsSql)->fetchAll(PDO::FETCH_ASSOC);

// Build lookup tables
$taxonDict = [];
$taxonParents = [];
foreach ($allTaxons as $t) {
    $taxonDict[$t['id']] = $t['name'];
    $taxonParents[$t['id']] = $t['parent_id'];
}

$productTaxonSql = "SELECT product_id, taxon_id FROM sylius_product_taxon";
$productTaxons = $pdo->query($productTaxonSql)->fetchAll(PDO::FETCH_ASSOC);

foreach ($productTaxons as $pt) {
    $pid = $pt['product_id'];
    if (isset($productDict[$pid])) {
        $tid = $pt['taxon_id'];
        
        // Traverse up the tree to get all ancestors
        $currentTid = $tid;
        while ($currentTid) {
            if (isset($taxonDict[$currentTid])) {
                $name = $taxonDict[$currentTid];
                if (!in_array($name, $productDict[$pid]['taxons'])) {
                    $productDict[$pid]['taxons'][] = $name;
                }
            }
            $currentTid = $taxonParents[$currentTid] ?? null;
        }
    }
}


// ──────────────────────────────────────────────────────────────
// 3. Fetch Price (WEB_EUR)
// ──────────────────────────────────────────────────────────────
$priceRows = $pdo->query("
    SELECT pv.product_id, MIN(cp.price) AS min_price
    FROM sylius_product_variant pv
    JOIN sylius_channel_pricing cp ON cp.product_variant_id = pv.id
    WHERE cp.channel_code = 'WEB_EUR' AND cp.price > 0
    GROUP BY pv.product_id
")->fetchAll(PDO::FETCH_ASSOC);
foreach ($priceRows as $r) {
    $pid = $r['product_id'];
    if (isset($productDict[$pid])) {
        $productDict[$pid]['price'] = round($r['min_price'] / 100, 2);
    }
}

// ──────────────────────────────────────────────────────────────
// 4. Output JSON
// ──────────────────────────────────────────────────────────────
// Ensure the output directory exists
$outDir = '/srv/sylius/api/faiss_index';
if (!is_dir($outDir)) {
    mkdir($outDir, 0777, true);
}

$outputFile = $outDir . '/products_metadata.json';
file_put_contents($outputFile, json_encode(array_values($productDict), JSON_PRETTY_PRINT | JSON_UNESCAPED_UNICODE));

echo "Exported " . count($productDict) . " products to $outputFile\n";
