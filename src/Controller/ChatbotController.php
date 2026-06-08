<?php

namespace App\Controller;

use App\Entity\Product\Product;
use Doctrine\ORM\EntityManagerInterface;
use Psr\Log\LoggerInterface;
use Sylius\Component\Channel\Context\ChannelContextInterface;
use Sylius\Component\Core\Model\ChannelInterface;
use Sylius\Component\Core\Model\ProductInterface;
use Sylius\Component\Core\Repository\ProductRepositoryInterface;
use Sylius\Component\Locale\Context\LocaleContextInterface;
use Symfony\Bundle\FrameworkBundle\Controller\AbstractController;
use Symfony\Component\HttpFoundation\JsonResponse;
use Symfony\Component\HttpFoundation\Request;
use Symfony\Component\HttpFoundation\Response;
use Symfony\Component\Routing\Annotation\Route;
use Symfony\Component\Security\Core\Authentication\Token\Storage\TokenStorageInterface;
use Symfony\Contracts\HttpClient\HttpClientInterface;

class ChatbotController extends AbstractController
{
    private HttpClientInterface $httpClient;
    private LoggerInterface $logger;
    private string $recommenderUrl;
    private TokenStorageInterface $tokenStorage;
    private ProductRepositoryInterface $productRepository;
    private LocaleContextInterface $localeContext;
    private ChannelContextInterface $channelContext;

    public function __construct(
        HttpClientInterface        $httpClient,
        LoggerInterface            $logger,
        string                     $recommenderUrl,
        TokenStorageInterface      $tokenStorage,
        ProductRepositoryInterface $productRepository,
        LocaleContextInterface     $localeContext,
        ChannelContextInterface    $channelContext
    ) {
        $this->httpClient        = $httpClient;
        $this->logger            = $logger;
        $this->recommenderUrl    = rtrim($recommenderUrl, '/');
        $this->tokenStorage      = $tokenStorage;
        $this->productRepository = $productRepository;
        $this->localeContext     = $localeContext;
        $this->channelContext    = $channelContext;
    }

    #[Route('/chatbot/chat', name: 'api_chatbot_chat', methods: ['POST'])]
    public function chat(Request $request): JsonResponse
    {
        $data    = json_decode($request->getContent(), true) ?? [];
        $message = trim((string) ($data['message'] ?? ''));
        $history = $data['history'] ?? [];

        if (empty($message)) {
            return $this->json(['error' => 'Message vide'], Response::HTTP_BAD_REQUEST);
        }

        $this->logger->info('[Chatbot] ─── NEW REQUEST ─── msg=' . $message);

        $userId = 0;
        $token  = $this->tokenStorage->getToken();
        if ($token !== null) {
            $user = $token->getUser();
            if ($user instanceof \Sylius\Component\Core\Model\ShopUserInterface) {
                $customer = $user->getCustomer();
                if ($customer !== null) {
                    $userId = (int) $customer->getId();
                }
            }
        }

        // ── Forward to FastAPI ──────────────────
        try {
            $apiResponse = $this->httpClient->request('POST', $this->recommenderUrl . '/chat', [
                'json'    => [
                    'user_id' => $userId,
                    'message' => $message,
                    'history' => $history,
                ],
                'timeout' => 8, // Give a little more time for the pipeline
            ]);
            $apiData = $apiResponse->toArray(false);
        } catch (\Throwable $e) {
            $this->logger->error('[Chatbot] FastAPI call failed: ' . $e->getMessage());
            return $this->errorResponse();
        }

        $reply = $apiData['reply'] ?? 'Voici quelques recommandations :';
        $fastApiProducts = $apiData['products'] ?? [];

        // Forward the pre-compiled metadata directly from FastAPI to eliminate N+1 database queries
        // This dramatically reduces latency as it avoids loading products, translations, and variants via Doctrine.
        $finalProducts = $fastApiProducts;

        return $this->json([
            'reply'    => $reply,
            'products' => $finalProducts,
            'intent'   => $apiData['intent'] ?? 'unknown',
        ]);
    }

    private function buildProductRow(ProductInterface $product, string $localeCode, ChannelInterface $channel): ?array
    {
        $translation = $product->getTranslation($localeCode);

        // Strict image check
        $imageUrl = null;
        $images   = $product->getImages();
        if (!$images->isEmpty()) {
            $imageUrl = '/media/image/' . $images->first()->getPath();
        }
        if (empty($imageUrl)) {
            return null;
        }

        $price          = null;
        $priceFormatted = null;
        $variant        = $product->getVariants()->first();
        if ($variant) {
            $cp = $variant->getChannelPricingForChannel($channel);
            if ($cp) {
                $price          = $cp->getPrice();
                $priceFormatted = number_format($price / 100, 2, ',', ' ') . ' €';
            }
        }

        $name = $translation ? $translation->getName() : 'Produit #' . $product->getId();
        $slug = $translation ? $translation->getSlug() : null;

        return [
            'product_id'  => $product->getId(),
            'name'        => $name,
            'slug'        => $slug,
            'image_url'   => $imageUrl,
            'price'       => $priceFormatted,
            'price_cents' => $price,
            'url'         => '/fr_FR/products/' . ($slug ?? $product->getId()),
        ];
    }

    private function errorResponse(): JsonResponse
    {
        return $this->json([
            'reply'    => "Je suis désolé, je rencontre des difficultés techniques. Veuillez réessayer plus tard.",
            'products' => []
        ]);
    }
}
