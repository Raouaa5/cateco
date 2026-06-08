<?php

declare(strict_types=1);

namespace App\EventListener;

use Sylius\Bundle\UiBundle\Menu\Event\MenuBuilderEvent;

/**
 * Removes unwanted entries from the Sylius admin sidebar:
 * - "Options de produit" (product_option)
 * - "Stock" (inventory)
 * - "Attributs" (attributes)
 * - "Abonnements" (subscriptions, Mollie)
 * - "Devises" (currencies)
 * - "Taux de change" (exchange_rates)
 * - "Pays" (countries)
 * - "Zones" (zones)
 * - "Locales" (locales)
 * - "Catégories de taxe" (tax_categories)
 * - "Taux de taxe" (tax_rates)
 * - "Support officiel" (official_support)
 */
final class AdminMenuListener
{
    public function removeProductOptions(MenuBuilderEvent $event): void
    {
        $menu = $event->getMenu();

        // Remove from Catalogue
        $catalog = $menu->getChild('catalog');
        if ($catalog !== null) {
            $catalog->removeChild('options');
            $catalog->removeChild('inventory');
            $catalog->removeChild('attributes');
        }

        // Remove from Ventes
        $sales = $menu->getChild('sales');
        if ($sales !== null) {
            $sales->removeChild('mollie_subscriptions');
        }

        // Remove from Configuration
        $configuration = $menu->getChild('configuration');
        if ($configuration !== null) {
            $configuration->removeChild('currencies');
            $configuration->removeChild('exchange_rates');
            $configuration->removeChild('countries');
            $configuration->removeChild('zones');
            $configuration->removeChild('locales');
            $configuration->removeChild('tax_categories');
            $configuration->removeChild('tax_rates');
            $configuration->removeChild('shipping_categories');
        }

        // Remove Support Officiel group
        $menu->removeChild('official_support');

        // Remove Sylius Plus Administration ad
        $menu->removeChild('sylius.ui.administration');
    }
}
