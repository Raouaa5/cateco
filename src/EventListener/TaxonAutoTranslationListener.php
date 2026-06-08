<?php

declare(strict_types=1);

namespace App\EventListener;

use Sylius\Component\Core\Model\TaxonInterface;
use Sylius\Component\Taxonomy\Model\TaxonTranslationInterface;
use Symfony\Component\EventDispatcher\GenericEvent;
use Symfony\Component\String\Slugger\AsciiSlugger;

/**
 * Auto-fills taxon translation (name + slug) from the taxon code
 * so the translations section can be hidden from the admin form.
 */
class TaxonAutoTranslationListener
{
    private AsciiSlugger $slugger;

    public function __construct()
    {
        $this->slugger = new AsciiSlugger();
    }

    public function onTaxonPreCreate(GenericEvent $event): void
    {
        $taxon = $event->getSubject();
        if (!$taxon instanceof TaxonInterface) {
            return;
        }

        $this->autoFillTranslations($taxon);
    }

    public function onTaxonPreUpdate(GenericEvent $event): void
    {
        $taxon = $event->getSubject();
        if (!$taxon instanceof TaxonInterface) {
            return;
        }

        $this->autoFillTranslations($taxon);
    }

    private function autoFillTranslations(TaxonInterface $taxon): void
    {
        $code = $taxon->getCode();
        if (empty($code)) {
            return;
        }

        // Generate a human-readable name from the code (replace dashes/underscores with spaces, capitalize)
        $humanName = ucwords(str_replace(['-', '_'], ' ', $code));

        // Generate a URL-safe slug from the code
        $slug = strtolower((string) $this->slugger->slug($code));

        foreach ($taxon->getTranslations() as $translation) {
            /** @var TaxonTranslationInterface $translation */
            if (empty($translation->getName())) {
                $translation->setName($humanName);
            }
            if (empty($translation->getSlug())) {
                $translation->setSlug($slug);
            }
        }
    }
}
