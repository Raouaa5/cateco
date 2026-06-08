<?php

declare(strict_types=1);

namespace App\Controller;

use Doctrine\ORM\EntityManagerInterface;
use Sylius\Bundle\OrderBundle\Factory\AddToCartCommandFactoryInterface;
use Sylius\Component\Core\Factory\CartItemFactoryInterface;
use Sylius\Component\Core\Model\OrderItemInterface;
use Sylius\Component\Core\Model\ProductVariantInterface;
use Sylius\Component\Core\Repository\ProductVariantRepositoryInterface;
use Sylius\Component\Order\Context\CartContextInterface;
use Sylius\Component\Order\Modifier\OrderItemQuantityModifierInterface;
use Symfony\Bundle\FrameworkBundle\Controller\AbstractController;
use Symfony\Component\EventDispatcher\EventDispatcherInterface;
use Symfony\Component\EventDispatcher\GenericEvent;
use Symfony\Component\HttpFoundation\JsonResponse;
use Symfony\Component\HttpFoundation\Request;
use Sylius\Component\Order\SyliusCartEvents;

final class AjaxCartController extends AbstractController
{
    public function __construct(
        private readonly CartContextInterface $cartContext,
        private readonly CartItemFactoryInterface $cartItemFactory,
        private readonly OrderItemQuantityModifierInterface $orderItemQuantityModifier,
        private readonly AddToCartCommandFactoryInterface $addToCartCommandFactory,
        private readonly EntityManagerInterface $entityManager,
        private readonly EventDispatcherInterface $eventDispatcher,
        private readonly ProductVariantRepositoryInterface $productVariantRepository,
    ) {}

    public function addItem(Request $request, int $variantId): JsonResponse
    {
        if (!$this->getUser()) {
            return new JsonResponse(['error' => 'Unauthorized'], 401);
        }

        /** @var ProductVariantInterface|null $variant */
        $variant = $this->productVariantRepository->find($variantId);
        if (!$variant) {
            return new JsonResponse(['error' => 'Variant not found'], 404);
        }

        $cart = $this->cartContext->getCart();

        // createNew() from CartItemFactory creates a bare item.
        // CRITICAL: We MUST call orderItemQuantityModifier->modify() to create
        // OrderItemUnit objects. Without units, item.total = 0!
        $orderItem = $this->cartItemFactory->createNew();
        $orderItem->setVariant($variant);
        $this->orderItemQuantityModifier->modify($orderItem, 1);

        // Build the Sylius AddToCart command and dispatch it.
        // CART_ITEM_ADD listener handles merging duplicates into existing lines.
        $addToCartCommand = $this->addToCartCommandFactory->createWithCartAndCartItem($cart, $orderItem);
        $this->eventDispatcher->dispatch(new GenericEvent($addToCartCommand), SyliusCartEvents::CART_ITEM_ADD);

        // CART_CHANGE listener (OrderRecalculationListener) re-runs the full
        // OrderProcessor pipeline: prices, taxes, promotions, totals.
        $this->eventDispatcher->dispatch(new GenericEvent($cart), SyliusCartEvents::CART_CHANGE);

        $this->entityManager->persist($cart);
        $this->entityManager->flush();

        // Build JSON items payload
        $items = [];
        /** @var OrderItemInterface $item */
        foreach ($cart->getItems() as $item) {
            $itemVariant = $item->getVariant();
            $product     = $itemVariant?->getProduct();
            $imageUrl    = null;
            if ($product && !$product->getImages()->isEmpty()) {
                $img = $product->getImages()->first();
                $path = $img->getPath();
                $imageUrl = (str_starts_with($path, 'http')) ? $path : '/media/cache/sylius_shop_product_original/' . $path;
            }

            $items[] = [
                'id'             => $item->getId(),
                'name'           => $item->getProductName(),
                'quantity'       => $item->getQuantity(),
                'unit_price_int' => $item->getUnitPrice(),   // cents
                'image'          => $imageUrl,
                'remove_url'     => $this->generateUrl('app_cart_item_remove', ['id' => $item->getId()]),
            ];
        }

        return new JsonResponse([
            'success'      => true,
            'quantity'     => $cart->getTotalQuantity(),
            'items'        => $items,
            'total_int'    => $cart->getTotal(),   // cents
            'item_count'   => count($items),
            'checkout_url' => $this->generateUrl('sylius_shop_checkout_start'),
            'cart_url'     => $this->generateUrl('sylius_shop_cart_summary'),
        ]);
    }
}
