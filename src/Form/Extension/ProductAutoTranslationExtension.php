<?php

declare(strict_types=1);

namespace App\Form\Extension;

use Sylius\Bundle\ProductBundle\Form\Type\ProductType;
use Symfony\Component\Form\AbstractTypeExtension;
use Symfony\Component\Form\FormBuilderInterface;
use Symfony\Component\Form\FormEvent;
use Symfony\Component\Form\FormEvents;

/**
 * Automatically fills product translation name and slug from the code
 * BEFORE validation, so the translations section can be left empty
 * without causing form errors.
 * The primary locale is fr_FR.
 */
class ProductAutoTranslationExtension extends AbstractTypeExtension
{
    public static function getExtendedTypes(): iterable
    {
        return [ProductType::class];
    }

    public function buildForm(FormBuilderInterface $builder, array $options): void
    {
        $builder->addEventListener(FormEvents::PRE_SUBMIT, function (FormEvent $event): void {
            $data = $event->getData();
            if (empty($data) || !is_array($data)) {
                return;
            }

            $code = $data['code'] ?? '';
            if (empty($code)) {
                return;
            }

            // Generate a human-readable name from the code
            $humanName = ucwords(str_replace(['-', '_'], ' ', $code));
            // Generate a URL-safe slug from the code
            $slug = strtolower(str_replace(['_', ' '], '-', $code));

            if (isset($data['translations']) && is_array($data['translations'])) {
                foreach ($data['translations'] as $locale => &$translation) {
                    if (!is_array($translation)) {
                        continue;
                    }
                    // Auto-fill name if empty
                    if (empty($translation['name'])) {
                        $translation['name'] = $humanName;
                    }
                    // Auto-fill slug if empty - prefix with locale slug for fr_FR
                    if (empty($translation['slug'])) {
                        // For fr_FR use the slug directly, for other locales prefix with locale
                        if ($locale === 'fr_FR') {
                            $translation['slug'] = $slug;
                        } else {
                            $localePrefix = strtolower(substr($locale, 0, 2));
                            $translation['slug'] = $localePrefix . '/' . $slug;
                        }
                    }
                }
                unset($translation);
                $event->setData($data);
            }
        });
    }
}
