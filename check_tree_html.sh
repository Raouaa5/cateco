#!/bin/sh
# no set -e so we see all output

# 1. Get login page + CSRF token
curl -s -c /tmp/sylius/c.txt http://nginx/admin/login > /tmp/sylius/login.html
TOKEN=$(grep -o 'value="[a-zA-Z0-9_-]*"' /tmp/sylius/login.html | tail -1 | cut -d'"' -f2)
echo "Token: $TOKEN"

# 2. Login
curl -s -b /tmp/sylius/c.txt -c /tmp/sylius/c.txt \
    -X POST http://nginx/admin/login \
    --data-urlencode "_username=sylius" \
    --data-urlencode "_password=sylius" \
    --data-urlencode "_csrf_token=$TOKEN" \
    -L -o /tmp/sylius/r.html
echo "Login response size: $(wc -c < /tmp/sylius/r.html)"

# 3. Fetch taxon create page
curl -s -b /tmp/sylius/c.txt http://nginx/admin/taxons/new -o /tmp/sylius/page.html
echo "Page size: $(wc -c < /tmp/sylius/page.html)"

# 4. Check data-controller values
echo "=== data-controller values ==="
grep -o 'data-controller="[^"]*"' /tmp/sylius/page.html | sort -u | head -10

# 5. Check treeData value attribute (the key one)
echo "=== treeData value (first 200 chars) ==="
grep -o 'taxon-tree-tree-data-value="[^"]*"' /tmp/sylius/page.html | head -1 | cut -c1-300

# 6. Also check if the tree stimulus controller is loaded in the page
echo "=== TaxonTree controller reference in scripts ==="
grep -o 'TaxonTreeCont[^"]*' /tmp/sylius/page.html | head -3
