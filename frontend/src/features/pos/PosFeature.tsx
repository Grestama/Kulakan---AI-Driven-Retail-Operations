"use client";

import * as React from "react";
import QRCode from "qrcode";
import Link from "next/link";
import {
  Banknote,
  CheckCircle2,
  Clock,
  CreditCard,
  Mic,
  Minus,
  Plus,
  Printer,
  QrCode,
  Receipt,
  RefreshCw,
  ShoppingBag,
  ShoppingCart,
  Square,
  Trash2,
  Upload,
  XCircle,
} from "lucide-react";
import {
  dashboardService,
  paymentService,
  posService,
  productService,
  shiftService,
  systemService,
  voiceService,
} from "@/services";
import { useOptionalAuth } from "@/features/auth/AuthProvider";
import type { CashierShiftRecord } from "@/types/shift";
import { formatDateTimeID, formatNumber } from "@/lib/utils/format";
import { ApiClientError } from "@/types/api";
import type { DashboardPaymentSummaryResponse } from "@/types/dashboard";
import type { POSPaymentCapabilitiesResponse } from "@/types/paymentConfig";
import type { SystemCapabilitiesResponse } from "@/types/system";
import type {
  CartValidationResponse,
  EvaluatedVoiceItem,
  PaymentRecord,
  PosReceiptResponse,
  SaleRecord,
  VoiceProcessResponse,
} from "@/types/pos";
import type { ProductItem } from "@/types/product";
import {
  Alert,
  ConfirmationDialog,
  EmptyState,
  ErrorState,
  Modal,
  OperationStatusBanner,
  PosCatalogSkeleton,
  ScenarioAlert,
  SuccessState,
  useToast,
} from "@/components/feedback";
import { CurrencyDisplay, FeatureStatusBadge, PaymentStatusBadge } from "@/components/shared";
import {
  Badge,
  Button,
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
  Input,
  PageHeader,
  SearchInput,
  Select,
  Skeleton,
  StatusBadge,
  Textarea,
} from "@/components/ui";

interface EditableVoiceCandidate {
  original: EvaluatedVoiceItem;
  selectedProductId: string;
  quantity: string;
  include: boolean;
}

export function PosFeature() {
  const { pushToast } = useToast();
  const auth = useOptionalAuth();
  const currentUser = auth?.user ?? null;
  const isCashierOrAdmin =
    currentUser?.role === "cashier" || currentUser?.role === "store_admin";
  const [activeShift, setActiveShift] = React.useState<CashierShiftRecord | null>(null);

  // Catalog & Payment Summary
  const [products, setProducts] = React.useState<ProductItem[]>([]);
  const [capabilities, setCapabilities] = React.useState<SystemCapabilitiesResponse | null>(null);
  const [paymentCapabilities, setPaymentCapabilities] =
    React.useState<POSPaymentCapabilitiesResponse | null>(null);
  const [statusCheckCooldownUntil, setStatusCheckCooldownUntil] = React.useState<number>(0);
  const [isLoadingCatalog, setIsLoadingCatalog] = React.useState(true);
  const [catalogError, setCatalogError] = React.useState<ApiClientError | null>(null);
  const [productSearch, setProductSearch] = React.useState("");
  const [paymentSummary, setPaymentSummary] =
    React.useState<DashboardPaymentSummaryResponse | null>(null);
  const [recentSales, setRecentSales] = React.useState<SaleRecord[]>([]);

  // Voice recording state
  const [isRecording, setIsRecording] = React.useState(false);
  const [recordingSeconds, setRecordingSeconds] = React.useState(0);
  const [micDenied, setMicDenied] = React.useState(false);
  const [isProcessingVoice, setIsProcessingVoice] = React.useState(false);
  const [voiceResult, setVoiceResult] = React.useState<VoiceProcessResponse | null>(null);
  const [editableTranscript, setEditableTranscript] = React.useState("");
  const [isEditingTranscript, setIsEditingTranscript] = React.useState(false);
  const [voiceDraftItems, setVoiceDraftItems] = React.useState<EditableVoiceCandidate[]>([]);
  const [voiceError, setVoiceError] = React.useState<string | null>(null);
  const mediaRecorderRef = React.useRef<MediaRecorder | null>(null);
  const audioChunksRef = React.useRef<Blob[]>([]);
  const timerRef = React.useRef<ReturnType<typeof setInterval> | null>(null);
  const fileInputRef = React.useRef<HTMLInputElement | null>(null);

  // Cart & Checkout state
  const [cart, setCart] = React.useState<SaleRecord | null>(null);
  const [validation, setValidation] = React.useState<CartValidationResponse | null>(null);
  const [isCartBusy, setIsCartBusy] = React.useState(false);
  const [confirmCheckoutOpen, setConfirmCheckoutOpen] = React.useState(false);

  // Dynamic QRIS & Cash Payment state
  const [activeSale, setActiveSale] = React.useState<SaleRecord | null>(null);
  const [payment, setPayment] = React.useState<PaymentRecord | null>(null);
  const [cashReceivedInput, setCashReceivedInput] = React.useState<string>("");
  const [cashChangeAmount, setCashChangeAmount] = React.useState<string | null>(null);
  const [renderedQrDataUrl, setRenderedQrDataUrl] = React.useState<string | null>(null);
  const [qrisSecondsLeft, setQrisSecondsLeft] = React.useState<number | null>(null);
  const [isPaymentBusy, setIsPaymentBusy] = React.useState(false);
  const [cancelPaymentOpen, setCancelPaymentOpen] = React.useState(false);
  const [receiptModal, setReceiptModal] = React.useState<PosReceiptResponse | null>(null);

  const loadPosContext = React.useCallback(async () => {
    setIsLoadingCatalog(true);
    setCatalogError(null);
    try {
      const [prodRes, paySum, salesRes] = await Promise.all([
        productService.listProducts({ status: "active", limit: 200, offset: 0 }).catch((err) => {
          setCatalogError(
            err instanceof ApiClientError
            ? err
            : new ApiClientError({
                status: 0,
                code: "CATALOG_LOAD_FAILED",
                userTitle: "Gagal memuat katalog produk",
                userMessage: "Daftar produk aktif tidak dapat dimuat dari server.",
                nextStep: "Periksa koneksi lalu coba muat ulang.",
                isRetryable: true,
              }),
        );
        return {
          items: [],
          total: 0,
          offset: 0,
          limit: 200,
        };
      }),
      dashboardService.getPaymentSummary({ period: "today" }).catch(() => null),
      posService.listSales({ limit: 8, offset: 0 }).catch(() => ({
        items: [],
        total: 0,
        offset: 0,
        limit: 8,
      })),
    ]);
      setProducts(prodRes.items);
      setPaymentSummary(paySum);
      setRecentSales(salesRes.items);
    } finally {
      setIsLoadingCatalog(false);
    }
  }, []);

  React.useEffect(() => {
    void loadPosContext();
  }, [loadPosContext]);

  React.useEffect(() => {
    let active = true;
    systemService
      .getCapabilities()
      .then((res) => {
        if (active) setCapabilities(res);
      })
      .catch(() => {
        // Non-blocking runtime capability hint
      });
    paymentService
      .getCapabilities()
      .then((res) => {
        if (active) setPaymentCapabilities(res);
      })
      .catch(() => {
        // Default safely to Cash-only if capabilities lookup fails
      });
    if (currentUser?.role === "cashier") {
      shiftService
        .getCurrentShift()
        .then((sh) => {
          if (active) setActiveShift(sh);
        })
        .catch(() => {
          // Non-blocking shift status badge
        });
    }
    return () => {
      active = false;
    };
  }, [currentUser?.role]);

  React.useEffect(() => {
    const qrString = payment?.active_attempt?.qr_string;
    if (!qrString) {
      setRenderedQrDataUrl(null);
      return;
    }
    let active = true;
    void QRCode.toDataURL(qrString, { width: 260, margin: 2 }).then(
      (url) => {
        if (active) setRenderedQrDataUrl(url);
      },
      () => {
        if (active) setRenderedQrDataUrl(null);
      },
    );
    return () => {
      active = false;
    };
  }, [payment?.active_attempt?.qr_string]);

  React.useEffect(() => {
    const expiresAt = payment?.active_attempt?.qris_expires_at;
    if (!expiresAt || payment?.status !== "pending") {
      setQrisSecondsLeft(null);
      return;
    }
    const targetMs = new Date(expiresAt).getTime();
    if (Number.isNaN(targetMs)) {
      setQrisSecondsLeft(null);
      return;
    }
    const computeRemaining = () => Math.max(0, Math.floor((targetMs - Date.now()) / 1000));
    setQrisSecondsLeft(computeRemaining());
    const id = setInterval(() => {
      setQrisSecondsLeft(computeRemaining());
    }, 1000);
    return () => clearInterval(id);
  }, [payment?.active_attempt?.qris_expires_at, payment?.status]);

  // Lightweight DB-only polling while QRIS is pending (webhook updates DB without hitting Midtrans GET Status)
  React.useEffect(() => {
    if (!activeSale || payment?.status !== "pending") return;
    let active = true;
    const pollId = setInterval(() => {
      void paymentService
        .getPaymentBySale(activeSale.id)
        .then((latest) => {
          if (!active) return;
          if (latest.status !== payment.status) {
            setPayment(latest);
            if (latest.status === "paid") {
              pushToast({
                tone: "success",
                title: "Pembayaran QRIS terkonfirmasi Lunas",
                message: "Notifikasi webhook diterima. Stok FEFO telah dipotong.",
              });
              void loadPosContext();
            }
          }
        })
        .catch(() => {
          // Silent retry next interval
        });
    }, 5000);
    return () => {
      active = false;
      clearInterval(pollId);
    };
  }, [activeSale, payment?.status, loadPosContext, pushToast]);

  const stopRecordingTracks = () => {
    if (timerRef.current) {
      clearInterval(timerRef.current);
      timerRef.current = null;
    }
    const mr = mediaRecorderRef.current;
    if (mr && mr.stream) {
      for (const track of mr.stream.getTracks()) track.stop();
    }
  };

  React.useEffect(() => () => stopRecordingTracks(), []);

  const submitAudioToVoiceAI = async (blob: Blob, filename: string) => {
    setIsProcessingVoice(true);
    setVoiceError(null);
    try {
      const res = await voiceService.processAudio(blob, filename, "id");
      setVoiceResult(res);
      setEditableTranscript(res.transcript ?? "");
      setIsEditingTranscript(false);
      setVoiceDraftItems(
        res.evaluation.items.map((item) => ({
          original: item,
          selectedProductId:
            item.matched_product_id ?? item.candidates[0]?.product_id ?? "",
          quantity: item.quantity ? String(item.quantity) : "1",
          include: item.match_status === "MATCHED" && item.ready_for_cart_draft,
        })),
      );
      if (res.intent === "UNKNOWN" || res.evaluation.items.length === 0) {
        setVoiceError(
          "Perintah suara tidak berisi item pesanan yang dikenali. Ulangi pengucapan atau pilih produk manual.",
        );
      }
    } catch (err) {
      const apiErr = err instanceof ApiClientError ? err : null;
      setVoiceError(
        apiErr?.userMessage ??
          "Layanan Voice AI tidak dapat memproses audio saat ini. Gunakan input manual di bawah.",
      );
    } finally {
      setIsProcessingVoice(false);
    }
  };

  const handleStartRecording = async () => {
    setMicDenied(false);
    setVoiceError(null);
    if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === "undefined") {
      setVoiceError(
        "Browser ini belum mendukung perekaman mikrofon langsung. Unggah file audio atau pilih produk secara manual.",
      );
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const preferredMime = MediaRecorder.isTypeSupported("audio/webm")
        ? "audio/webm"
        : MediaRecorder.isTypeSupported("audio/ogg")
          ? "audio/ogg"
          : "";
      const recorder = preferredMime
        ? new MediaRecorder(stream, { mimeType: preferredMime })
        : new MediaRecorder(stream);

      audioChunksRef.current = [];
      recorder.ondataavailable = (ev) => {
        if (ev.data.size > 0) audioChunksRef.current.push(ev.data);
      };
      recorder.onstop = () => {
        const mime = recorder.mimeType || "audio/webm";
        const ext = mime.includes("ogg") ? "ogg" : mime.includes("mp4") ? "m4a" : "webm";
        const audioBlob = new Blob(audioChunksRef.current, { type: mime });
        stopRecordingTracks();
        if (audioBlob.size > 0) {
          void submitAudioToVoiceAI(audioBlob, `kasir-${Date.now()}.${ext}`);
        }
      };

      mediaRecorderRef.current = recorder;
      recorder.start();
      setRecordingSeconds(0);
      setIsRecording(true);
      timerRef.current = setInterval(() => {
        setRecordingSeconds((s) => s + 1);
      }, 1000);
    } catch {
      setMicDenied(true);
    }
  };

  const handleStopRecording = () => {
    setIsRecording(false);
    if (mediaRecorderRef.current && mediaRecorderRef.current.state !== "inactive") {
      mediaRecorderRef.current.stop();
    }
  };

  const handleUploadAudioFile = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (file) {
      void submitAudioToVoiceAI(file, file.name);
      e.target.value = "";
    }
  };

  const handleApplyVoiceToCart = async () => {
    const chosen = voiceDraftItems.filter(
      (d) => d.include && d.selectedProductId && Number(d.quantity) >= 1,
    );
    if (chosen.length === 0) {
      pushToast({
        tone: "warning",
        title: "Belum ada item siap masuk keranjang",
        message: "Pilih produk dan centang minimal satu item hasil suara yang telah diperiksa.",
      });
      return;
    }

    setIsCartBusy(true);
    setValidation(null);
    try {
      if (!cart) {
        const created = await posService.createCartFromVoice({
          voice_status: voiceResult?.status,
          intent: voiceResult?.intent,
          transcript: editableTranscript.trim() || voiceResult?.transcript,
          allow_partial_valid: true,
          items: chosen.map((c) => ({
            product_mention: c.original.product_mention,
            match_status: "MATCHED",
            matched_product_id: c.selectedProductId,
            resolved_product_id: c.selectedProductId,
            quantity: Number.parseInt(c.quantity, 10),
            quantity_status: "valid",
            ready_for_cart_draft: true,
          })),
        });
        setCart(created);
      } else {
        let updated = cart;
        for (const c of chosen) {
          updated = await posService.addCartItem(
            updated.id,
            c.selectedProductId,
            Number.parseInt(c.quantity, 10),
            "voice",
          );
        }
        setCart(updated);
      }
      setVoiceResult(null);
      setEditableTranscript("");
      setIsEditingTranscript(false);
      setVoiceDraftItems([]);
      pushToast({
        tone: "success",
        title: "Item suara masuk keranjang",
        message: "Harga diambil otomatis dari katalog resmi toko.",
      });
    } catch (err) {
      const apiErr = err instanceof ApiClientError ? err : null;
      pushToast({
        tone: "danger",
        title: apiErr?.userTitle ?? "Gagal memasukkan item ke keranjang",
        message: apiErr?.userMessage ?? "Periksa kembali item yang dipilih.",
      });
    } finally {
      setIsCartBusy(false);
    }
  };

  const handleAddManualProduct = async (product: ProductItem) => {
    setIsCartBusy(true);
    setValidation(null);
    try {
      if (!cart) {
        const created = await posService.createCart([{ product_id: product.id, quantity: 1 }]);
        setCart(created);
      } else {
        const updated = await posService.addCartItem(cart.id, product.id, 1, "manual");
        setCart(updated);
      }
    } catch (err) {
      const apiErr = err instanceof ApiClientError ? err : null;
      pushToast({
        tone: "danger",
        title: apiErr?.userTitle ?? "Gagal menambah produk",
        message: apiErr?.userMessage ?? "Coba kembali.",
      });
    } finally {
      setIsCartBusy(false);
    }
  };

  const handleUpdateQty = async (itemId: string, nextQty: number) => {
    if (!cart) return;
    setIsCartBusy(true);
    setValidation(null);
    try {
      const updated =
        nextQty <= 0
          ? await posService.removeCartItem(cart.id, itemId)
          : await posService.updateCartItem(cart.id, itemId, nextQty);
      setCart(updated);
    } catch (err) {
      const apiErr = err instanceof ApiClientError ? err : null;
      pushToast({
        tone: "danger",
        title: apiErr?.userTitle ?? "Gagal mengubah jumlah",
        message: apiErr?.userMessage ?? "Coba lagi.",
      });
    } finally {
      setIsCartBusy(false);
    }
  };

  const handleValidateBeforeCheckout = async () => {
    if (!cart || cart.items.length === 0) return;
    setIsCartBusy(true);
    try {
      const res = await posService.prepareCheckout(cart.id);
      setValidation(res);
      setCart(res.sale);
      if (res.is_ready_for_confirmation) {
        setConfirmCheckoutOpen(true);
      } else {
        pushToast({
          tone: "warning",
          title: "Perlu penyesuaian keranjang",
          message: "Stok batch FEFO atau harga perlu diperiksa sebelum konfirmasi.",
        });
      }
    } catch (err) {
      const apiErr = err instanceof ApiClientError ? err : null;
      pushToast({
        tone: "danger",
        title: apiErr?.userTitle ?? "Validasi stok gagal",
        message: apiErr?.userMessage ?? "Coba kembali.",
      });
    } finally {
      setIsCartBusy(false);
    }
  };

  const handleConfirmCheckoutAndGenerateQRIS = async () => {
    if (!cart) return;
    setIsCartBusy(true);
    try {
      const confirmedSale = await posService.confirmCheckout(cart.id, {
        idempotency_key: `checkout-${cart.id}`,
        expected_grand_total: cart.grand_total,
        accept_price_changes: true,
      });
      setConfirmCheckoutOpen(false);
      setCart(null);
      setValidation(null);
      setActiveSale(confirmedSale);
      setCashReceivedInput(String(Number(confirmedSale.grand_total)));
      setCashChangeAmount(null);

      // Immediately request Midtrans Dynamic QRIS from backend
      setIsPaymentBusy(true);
      try {
        const pay = await paymentService.createQRISPayment(
          confirmedSale.id,
          `qris-${confirmedSale.id}`,
        );
        setPayment(pay);
        pushToast({
          tone: "info",
          title: "QRIS Dinamis siap dipindai",
          message: "Menunggu konfirmasi pembayaran terverifikasi dari payment gateway.",
        });
      } catch (payErr) {
        const apiErr = payErr instanceof ApiClientError ? payErr : null;
        pushToast({
          tone: "warning",
          title: apiErr?.userTitle ?? "Order tercatat, QRIS belum terbuat",
          message:
            apiErr?.userMessage ??
            "Coba klik Buat QRIS Ulang pada panel pembayaran tanpa membuat order baru.",
        });
      } finally {
        setIsPaymentBusy(false);
      }
      await loadPosContext();
    } catch (err) {
      const apiErr = err instanceof ApiClientError ? err : null;
      pushToast({
        tone: "danger",
        title: apiErr?.userTitle ?? "Konfirmasi transaksi gagal",
        message: apiErr?.userMessage ?? "Periksa ketersediaan stok FEFO.",
      });
      setConfirmCheckoutOpen(false);
    } finally {
      setIsCartBusy(false);
    }
  };

  const handleConfirmCheckoutForCash = async () => {
    if (!cart) return;
    setIsCartBusy(true);
    try {
      const confirmedSale = await posService.confirmCheckout(cart.id, {
        idempotency_key: `checkout-${cart.id}`,
        expected_grand_total: cart.grand_total,
        accept_price_changes: true,
      });
      setConfirmCheckoutOpen(false);
      setCart(null);
      setValidation(null);
      setPayment(null);
      setActiveSale(confirmedSale);
      setCashReceivedInput(String(Number(confirmedSale.grand_total)));
      setCashChangeAmount(null);
      pushToast({
        tone: "info",
        title: "Order Siap Dibayar Tunai",
        message: "Masukkan nominal uang tunai diterima lalu klik Terima Pembayaran Tunai.",
      });
      await loadPosContext();
    } catch (err) {
      const apiErr = err instanceof ApiClientError ? err : null;
      pushToast({
        tone: "danger",
        title: apiErr?.userTitle ?? "Konfirmasi transaksi gagal",
        message: apiErr?.userMessage ?? "Periksa ketersediaan stok FEFO.",
      });
      setConfirmCheckoutOpen(false);
    } finally {
      setIsCartBusy(false);
    }
  };

  const handleRecordCashPayment = async () => {
    if (!activeSale) return;
    const cashNum = Number(cashReceivedInput || "0");
    if (!Number.isFinite(cashNum) || cashNum <= 0) return;
    setIsPaymentBusy(true);
    try {
      const res = await paymentService.recordCashPayment({
        sale_id: activeSale.id,
        cash_received: cashNum.toFixed(2),
        idempotency_key: `cash-${activeSale.id}`,
      });
      setPayment(res.payment);
      setCashChangeAmount(res.change_amount);
      pushToast({
        tone: "success",
        title: "Pembayaran Tunai Lunas",
        message: `Kembalian: Rp ${Number(res.change_amount).toLocaleString("id-ID")}. Stok FEFO telah dipotong.`,
      });
      await loadPosContext();
    } catch (err) {
      const apiErr = err instanceof ApiClientError ? err : null;
      pushToast({
        tone: "danger",
        title: apiErr?.userTitle ?? "Pembayaran tunai gagal",
        message: apiErr?.userMessage ?? "Periksa nominal uang diterima.",
      });
    } finally {
      setIsPaymentBusy(false);
    }
  };

  const handleRetryGenerateQRIS = async () => {
    if (!activeSale) return;
    setIsPaymentBusy(true);
    try {
      const pay = await paymentService.createQRISPayment(
        activeSale.id,
        `qris-${activeSale.id}-${Date.now()}`,
      );
      setPayment(pay);
    } catch (err) {
      const apiErr = err instanceof ApiClientError ? err : null;
      pushToast({
        tone: "danger",
        title: apiErr?.userTitle ?? "Gagal membuat QRIS",
        message: apiErr?.userMessage ?? "Payment gateway belum merespons.",
      });
    } finally {
      setIsPaymentBusy(false);
    }
  };

  const handleCheckPaymentStatus = async (reconcile = false) => {
    if (!payment) return;
    const now = Date.now();
    if (!reconcile && now < statusCheckCooldownUntil) {
      const waitSec = Math.ceil((statusCheckCooldownUntil - now) / 1000);
      pushToast({
        tone: "info",
        title: "Tunggu sebentar",
        message: `Cek status ke Midtrans dapat diulang dalam ${waitSec} detik (status otomatis diperbarui oleh webhook).`,
      });
      return;
    }
    if (!reconcile) {
      setStatusCheckCooldownUntil(now + 4000);
    }
    setIsPaymentBusy(true);
    try {
      const updated = reconcile
        ? await paymentService.reconcilePayment(payment.id)
        : await paymentService.checkPaymentStatus(payment.id);
      setPayment(updated);
      if (updated.status === "paid") {
        pushToast({
          tone: "success",
          title: "Pembayaran terverifikasi Lunas",
          message: "Stok FEFO telah dipotong satu kali dan bukti transaksi resmi siap dilihat.",
        });
      }
      await loadPosContext();
    } catch (err) {
      const apiErr = err instanceof ApiClientError ? err : null;
      pushToast({
        tone: "warning",
        title: apiErr?.userTitle ?? "Status pembayaran belum berubah",
        message: apiErr?.userMessage ?? "Periksa kembali beberapa saat lagi.",
      });
    } finally {
      setIsPaymentBusy(false);
    }
  };

  const handleCancelPayment = async () => {
    if (!payment) return;
    setIsPaymentBusy(true);
    try {
      const cancelled = await paymentService.cancelPayment(
        payment.id,
        "Dibatalkan oleh kasir sebelum pembayaran selesai",
      );
      setPayment(cancelled);
      setCancelPaymentOpen(false);
      pushToast({ tone: "info", title: "Pembayaran dibatalkan" });
      await loadPosContext();
    } catch (err) {
      const apiErr = err instanceof ApiClientError ? err : null;
      pushToast({
        tone: "danger",
        title: apiErr?.userTitle ?? "Gagal membatalkan pembayaran",
        message: apiErr?.userMessage ?? "Pembayaran mungkin sudah diproses.",
      });
    } finally {
      setIsPaymentBusy(false);
    }
  };

  const handleOpenReceipt = async (saleId: string, isPaid: boolean) => {
    try {
      const rec = isPaid
        ? await posService.getFinalReceipt(saleId)
        : await posService.getReceiptPreview(saleId);
      setReceiptModal(rec);
    } catch (err) {
      const apiErr = err instanceof ApiClientError ? err : null;
      pushToast({
        tone: "danger",
        title: apiErr?.userTitle ?? "Gagal memuat struk",
        message: apiErr?.userMessage ?? "Coba kembali.",
      });
    }
  };

  const handleResumePendingSale = async (sale: SaleRecord) => {
    setActiveSale(sale);
    setPayment(null);
    setIsPaymentBusy(true);
    try {
      const existingPayment = await paymentService.getPaymentBySale(sale.id);
      setPayment(existingPayment);
    } catch {
      setPayment(null);
    } finally {
      setIsPaymentBusy(false);
    }
  };

  const filteredProducts = React.useMemo(() => {
    const q = productSearch.trim().toLowerCase();
    if (!q) return products;
    return products.filter(
      (p) =>
        p.name.toLowerCase().includes(q) ||
        p.category.toLowerCase().includes(q) ||
        p.aliases.some((a) => a.alias.toLowerCase().includes(q)),
    );
  }, [products, productSearch]);

  const formatDuration = (sec: number) =>
    `${String(Math.floor(sec / 60)).padStart(2, "0")}:${String(sec % 60).padStart(2, "0")}`;

  return (
    <div className="flex flex-col gap-5">
      <PageHeader
        title="Point of Sale"
        icon={<ShoppingBag className="h-5 w-5" />}
        accentTone="secondary"
        breadcrumbs={[{ label: "Kulakan" }, { label: "Point of Sale" }]}
        actions={
          <div className="flex flex-wrap items-center gap-2">
            {!isCashierOrAdmin ? (
              <FeatureStatusBadge status="optional" label="Modul Opsional" />
            ) : null}
            {currentUser?.role === "cashier" ? (
              <Link href="/shifts">
                <Badge tone={activeShift ? "success" : "warning"}>
                  <Clock className="mr-1 h-3.5 w-3.5" aria-hidden="true" />
                  {activeShift ? `Shift: ${activeShift.shift_number}` : "Shift Belum Dibuka"}
                </Badge>
              </Link>
            ) : null}
            {paymentCapabilities ? (
              <Badge
                tone={
                  paymentCapabilities.qris_status === "production"
                    ? "success"
                    : paymentCapabilities.qris_status === "sandbox"
                      ? "warning"
                      : "neutral"
                }
              >
                {paymentCapabilities.qris_status === "production"
                  ? "QRIS: Production"
                  : paymentCapabilities.qris_status === "sandbox"
                    ? "QRIS: Mode Sandbox"
                    : "POS Mode Tunai"}
              </Badge>
            ) : null}
            {capabilities ? (
              <FeatureStatusBadge
                status={capabilities.voice_ai.status}
                label={`Suara: ${capabilities.voice_ai.label}`}
              />
            ) : null}
          </div>
        }
      />

      {paymentCapabilities && !paymentCapabilities.qris_enabled ? (
        <Alert
          tone="info"
          title="POS Berjalan dalam Mode Tunai"
          message={
            currentUser?.role === "store_owner"
              ? `${paymentCapabilities.qris_message} Hubungkan akun Midtrans toko di menu Pengaturan -> Pembayaran (QRIS) bila ingin mengaktifkan QRIS Dinamis.`
              : paymentCapabilities.qris_message
          }
        />
      ) : null}

      {capabilities ? (
        <Alert
          tone="info"
          title="Status Asisten Suara & Verifikasi QRIS"
          message={`Asisten suara saat ini berstatus ${capabilities.voice_ai.label} (Bahasa Indonesia saja; bahasa daerah berada di roadmap). Status pembayaran QRIS diverifikasi resmi melalui notifikasi webhook server SHA-512 (${capabilities.qris_payment.label}), terpisah dari pengelolaan stok inti dan QR identitas pemasok.`}
        />
      ) : null}

      {isLoadingCatalog && !paymentSummary ? (
        <div
          role="status"
          aria-label="Memuat ringkasan transaksi hari ini..."
          className="grid grid-cols-1 gap-3 sm:grid-cols-3"
        >
          <Card variant="tonal-blue" padding="sm">
            <Skeleton className="h-3.5 w-36 rounded-lg" />
            <Skeleton className="mt-2 h-7 w-28 rounded-xl" />
            <Skeleton className="mt-1.5 h-3.5 w-40 max-w-full rounded-lg" />
          </Card>
          <Card variant="tonal-yellow" padding="sm">
            <Skeleton className="h-3.5 w-40 rounded-lg" />
            <Skeleton className="mt-2 h-7 w-24 rounded-xl" />
            <Skeleton className="mt-1.5 h-3.5 w-44 max-w-full rounded-lg" />
          </Card>
          <Card padding="sm">
            <Skeleton className="h-3.5 w-36 rounded-lg" />
            <Skeleton className="mt-2 h-7 w-16 rounded-xl" />
            <Skeleton className="mt-1.5 h-3.5 w-44 max-w-full rounded-lg" />
          </Card>
          <span className="sr-only">Memuat ringkasan transaksi hari ini...</span>
        </div>
      ) : paymentSummary ? (
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
          <Card variant="tonal-blue" padding="sm" className="flex flex-col justify-between">
            <div>
              <p className="text-xs font-medium text-on-primary-container">Transaksi Lunas Hari Ini</p>
              <p className="mt-1 text-xl font-bold tabular-nums">
                {formatNumber(paymentSummary.payments.paid_count)} transaksi
              </p>
            </div>
            <p className="mt-1 text-xs text-text-secondary">
              Diterima: <CurrencyDisplay amount={paymentSummary.payments.total_payments_received} />
            </p>
          </Card>
          <Card variant="tonal-yellow" padding="sm" className="flex flex-col justify-between">
            <div>
              <p className="text-xs font-medium text-on-secondary-container">Menunggu Pembayaran QRIS</p>
              <p className="mt-1 text-xl font-bold tabular-nums">
                {formatNumber(paymentSummary.payments.pending_count)} order
              </p>
            </div>
            <p className="mt-1 text-xs text-text-secondary">Belum memotong stok sebelum lunas</p>
          </Card>
          <Card padding="sm" className="flex flex-col justify-between">
            <div>
              <p className="text-xs font-medium text-text-muted">Perlu Rekonsiliasi / Gagal</p>
              <p className="mt-1 text-xl font-bold tabular-nums">
                {formatNumber(
                  paymentSummary.payments.reconciliation_required_count +
                    paymentSummary.payments.failed_count +
                    paymentSummary.payments.expired_count,
                )}
              </p>
            </div>
            <p className="mt-1 text-xs text-text-secondary">Status langsung dari payment gateway</p>
          </Card>
        </div>
      ) : null}

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12 lg:items-stretch">
        {/* Left: Voice AI Input + Manual Catalog */}
        <div className="flex flex-col gap-5 lg:col-span-7">
          <Card variant="hero" padding="lg">
            <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
              <div className="min-w-0 flex-1">
                <span className="inline-flex items-center gap-1.5 rounded-full bg-secondary px-3 py-1 text-xs font-semibold text-secondary-foreground">
                  <Mic className="h-3.5 w-3.5" />
                  Kasir Suara Bahasa Indonesia
                </span>
                <h2 className="mt-2.5 text-lg font-bold text-hero-foreground">
                  Rekam Pesanan Pelanggan
                </h2>
                <p className="mt-0.5 text-xs leading-relaxed text-hero-foreground/80">
                  Contoh: &ldquo;Dua kotak bakpia kacang hijau sama satu keripik tempe&rdquo;
                </p>
                {isRecording ? (
                  <div
                    aria-hidden="true"
                    className="mt-3 inline-flex items-center gap-1.5 rounded-full border border-white/20 bg-white/10 px-3 py-1.5"
                  >
                    <span className="h-2 w-2 rounded-full bg-secondary animate-pulse" />
                    <div className="flex h-4 items-center gap-0.5">
                      {[0, 120, 240, 80, 190, 310, 140].map((delay, i) => (
                        <span
                          key={i}
                          className="animate-voice-bar w-1 rounded-full bg-secondary"
                          style={{
                            height: "100%",
                            animationDelay: `${delay}ms`,
                          }}
                        />
                      ))}
                    </div>
                    <span className="ml-1 text-[11px] font-medium text-white tabular-nums">
                      Merekam audio {formatDuration(recordingSeconds)}
                    </span>
                  </div>
                ) : null}
              </div>

              <div className="flex shrink-0 flex-wrap items-center gap-2 sm:min-w-[11.5rem] sm:flex-col sm:items-stretch">
                {isRecording ? (
                  <Button
                    variant="danger"
                    size="lg"
                    onClick={handleStopRecording}
                    leftIcon={<Square className="h-4 w-4" />}
                    className="sm:w-full"
                  >
                    Hentikan ({formatDuration(recordingSeconds)})
                  </Button>
                ) : (
                  <Button
                    variant="secondary"
                    size="lg"
                    isLoading={isProcessingVoice}
                    loadingText="Memproses suara..."
                    onClick={() => void handleStartRecording()}
                    leftIcon={<Mic className="h-5 w-5" />}
                    className="sm:w-full"
                  >
                    Mulai Rekam
                  </Button>
                )}

                <input
                  ref={fileInputRef}
                  type="file"
                  accept="audio/*"
                  className="hidden"
                  onChange={handleUploadAudioFile}
                />
                <Button
                  variant="outline"
                  size="sm"
                  disabled={isProcessingVoice || isRecording}
                  onClick={() => fileInputRef.current?.click()}
                  leftIcon={<Upload className="h-4 w-4" />}
                  className="border-white/30 bg-white/10 text-white hover:bg-white/20 sm:w-full"
                >
                  Unggah Audio
                </Button>
              </div>
            </div>
          </Card>

          {isProcessingVoice ? (
            <OperationStatusBanner
              tone="info"
              label="Memproses & mencocokkan perintah suara..."
              description="Audio sedang ditranskripsikan dan dicocokkan dengan katalog produk resmi backend."
            />
          ) : null}
          {micDenied ? (
            <ScenarioAlert scenario="microphone_denied" onDismiss={() => setMicDenied(false)} />
          ) : null}
          {voiceError ? (
            <Alert tone="warning" title="Perlu Pemeriksaan Suara" message={voiceError} />
          ) : null}

          {/* Voice Extraction & Ambiguity Confirmation Panel (FR-007) */}
          {voiceResult ? (
            <Card variant="tonal-yellow">
              <CardHeader>
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <CardTitle>Hasil Transkripsi &amp; Konfirmasi Item</CardTitle>
                  <Badge tone="warning">Wajib Konfirmasi Kasir</Badge>
                </div>
                <div className="mt-1 flex flex-wrap items-center justify-between gap-2">
                  <CardDescription>
                    Transkripsi:{" "}
                    <strong className="text-text-primary">
                      &ldquo;{editableTranscript || voiceResult.transcript}&rdquo;
                    </strong>
                  </CardDescription>
                  <button
                    type="button"
                    onClick={() => setIsEditingTranscript((prev) => !prev)}
                    className="rounded-full border border-secondary-border bg-surface px-2.5 py-1 text-[11px] font-semibold text-on-secondary-container transition-colors hover:bg-secondary/20 cursor-pointer"
                  >
                    {isEditingTranscript ? "Selesai Ubah" : "Ubah Transkripsi"}
                  </button>
                </div>
              </CardHeader>
              <CardContent>
                {isEditingTranscript ? (
                  <div className="mb-3.5">
                    <Textarea
                      label="Koreksi Catatan Transkripsi"
                      rows={2}
                      value={editableTranscript}
                      onChange={(e) => setEditableTranscript(e.target.value)}
                      helperText="Koreksi teks di sini sebelum memasukkan item ke keranjang; produk final tetap mengikuti pilihan resmi di bawah."
                    />
                  </div>
                ) : null}
                <div className="flex flex-col gap-3">
                  {voiceDraftItems.map((entry, idx) => (
                    <div
                      key={idx}
                      className="rounded-2xl border border-border bg-surface p-3.5"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex items-center gap-2">
                          <input
                            type="checkbox"
                            checked={entry.include}
                            onChange={(e) =>
                              setVoiceDraftItems((prev) =>
                                prev.map((r, i) =>
                                  i === idx ? { ...r, include: e.target.checked } : r,
                                ),
                              )
                            }
                            aria-label={`Pilih ${entry.original.product_mention}`}
                            className="h-4 w-4 accent-primary"
                          />
                          <span className="text-sm font-semibold">
                            &ldquo;{entry.original.product_mention}&rdquo;
                          </span>
                        </div>
                        <StatusBadge
                          tone={
                            entry.original.match_status === "MATCHED"
                              ? "success"
                              : entry.original.match_status === "AMBIGUOUS"
                                ? "warning"
                                : "danger"
                          }
                          label={
                            entry.original.match_status === "MATCHED"
                              ? "Cocok"
                              : entry.original.match_status === "AMBIGUOUS"
                                ? "Ambigu — Pilih Produk"
                                : "Tidak Dikenali"
                          }
                        />
                      </div>

                      <div className="mt-3 grid grid-cols-1 gap-2.5 sm:grid-cols-12">
                        <div className="sm:col-span-8">
                          <Select
                            aria-label="Produk katalog"
                            value={entry.selectedProductId}
                            onChange={(e) =>
                              setVoiceDraftItems((prev) =>
                                prev.map((r, i) =>
                                  i === idx
                                    ? {
                                        ...r,
                                        selectedProductId: e.target.value,
                                        include: Boolean(e.target.value),
                                      }
                                    : r,
                                ),
                              )
                            }
                            placeholder="Pilih produk resmi dari katalog..."
                            options={(entry.original.candidates.length > 0
                              ? entry.original.candidates.map((c) => ({
                                  value: c.product_id,
                                  label: `${c.product_name} (kandidat)`,
                                }))
                              : []
                            ).concat(
                              products
                                .filter(
                                  (p) =>
                                    !entry.original.candidates.some((c) => c.product_id === p.id),
                                )
                                .map((p) => ({
                                  value: p.id,
                                  label: `${p.name} — Rp ${Number(p.sale_price).toLocaleString("id-ID")}`,
                                })),
                            )}
                          />
                        </div>
                        <div className="sm:col-span-4">
                          <Input
                            aria-label="Kuantitas"
                            type="number"
                            min="1"
                            value={entry.quantity}
                            onChange={(e) =>
                              setVoiceDraftItems((prev) =>
                                prev.map((r, i) =>
                                  i === idx ? { ...r, quantity: e.target.value } : r,
                                ),
                              )
                            }
                          />
                        </div>
                      </div>
                    </div>
                  ))}
                </div>
                <div className="mt-4 flex flex-wrap justify-end gap-2">
                  <Button
                    variant="outline"
                    size="sm"
                    onClick={() => {
                      setVoiceResult(null);
                      setVoiceDraftItems([]);
                    }}
                  >
                    Tutup
                  </Button>
                  <Button
                    variant="primary"
                    size="sm"
                    isLoading={isCartBusy}
                    onClick={() => void handleApplyVoiceToCart()}
                  >
                    Masukkan ke Keranjang
                  </Button>
                </div>
              </CardContent>
            </Card>
          ) : null}

          {/* Manual Product Catalog Fallback */}
          <Card className="flex flex-1 flex-col">
            <CardHeader>
              <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
                <div className="min-w-0 flex-1">
                  <CardTitle>Katalog Produk Aktif (Input Manual)</CardTitle>
                  <CardDescription>
                    Harga selalu mengikuti katalog resmi backend.
                  </CardDescription>
                </div>
                <SearchInput
                  value={productSearch}
                  onChange={setProductSearch}
                  placeholder="Cari produk / alias..."
                  className="w-full sm:w-64 shrink-0"
                />
              </div>
            </CardHeader>
            <CardContent className="flex flex-1 flex-col">
              {isLoadingCatalog && products.length === 0 ? (
                <PosCatalogSkeleton count={6} />
              ) : catalogError && products.length === 0 ? (
                <ErrorState
                  title={catalogError.userTitle}
                  description={catalogError.userMessage}
                  nextStep={catalogError.nextStep}
                  requestId={catalogError.requestId}
                  onRetry={() => void loadPosContext()}
                  className="flex-1"
                />
              ) : filteredProducts.length === 0 ? (
                <EmptyState
                  title="Produk tidak ditemukan"
                  description="Coba kata kunci lain atau pastikan produk berstatus Aktif."
                  className="flex-1"
                />
              ) : (
                <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
                  {filteredProducts.slice(0, 12).map((prod) => (
                    <div
                      key={prod.id}
                      className="kulakan-card-interactive flex items-center justify-between gap-2 rounded-2xl border border-border bg-surface-subtle/60 p-3.5 hover:bg-primary-soft/35"
                    >
                      <div className="min-w-0">
                        <p className="truncate text-sm font-semibold text-text-primary">
                          {prod.name}
                        </p>
                        <p className="text-xs text-text-secondary">
                          <CurrencyDisplay amount={prod.sale_price} /> / {prod.unit}
                        </p>
                      </div>
                      <Button
                        variant="primary"
                        size="sm"
                        disabled={isCartBusy}
                        onClick={() => void handleAddManualProduct(prod)}
                        leftIcon={<Plus className="h-3.5 w-3.5" />}
                      >
                        Tambah
                      </Button>
                    </div>
                  ))}
                </div>
              )}
            </CardContent>
          </Card>
        </div>

        {/* Right: Active Cart + Dynamic QRIS Payment Panel */}
        <div className="flex flex-col gap-5 lg:col-span-5">
          {/* Active Dynamic QRIS Payment Panel (FR-010..FR-012) */}
          {activeSale ? (
            <Card variant="surface" padding="lg" className="border-primary-border">
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <QrCode className="h-5 w-5 text-primary" />
                  <h2 className="text-base font-bold">Pembayaran Dynamic QRIS</h2>
                </div>
                {payment ? (
                  <PaymentStatusBadge status={payment.status} />
                ) : (
                  <Badge tone="warning">Belum Ada QRIS</Badge>
                )}
              </div>

              <p className="mt-1 font-mono text-xs text-text-muted">
                No. Transaksi: {activeSale.transaction_number ?? activeSale.id}
              </p>

              {/* Explicit 3-way status separation: Transaksi / Pembayaran / Stok */}
              <div className="mt-3 grid grid-cols-3 gap-2 rounded-2xl border border-border bg-surface-subtle/70 p-2.5 text-center">
                <div>
                  <p className="text-[10px] font-semibold uppercase tracking-wide text-text-muted">
                    Transaksi
                  </p>
                  <p className="mt-0.5 text-[11px] font-bold text-text-primary">
                    {activeSale.status === "paid"
                      ? "Selesai"
                      : activeSale.status === "awaiting_payment"
                        ? "Menunggu Bayar"
                        : activeSale.status === "cancelled"
                          ? "Dibatalkan"
                          : activeSale.status}
                  </p>
                </div>
                <div className="border-x border-border px-1">
                  <p className="text-[10px] font-semibold uppercase tracking-wide text-text-muted">
                    Pembayaran
                  </p>
                  <p className="mt-0.5 text-[11px] font-bold text-primary">
                    {payment?.status === "paid"
                      ? "Lunas"
                      : payment?.status === "pending"
                        ? "Menunggu QRIS"
                        : payment?.status === "expired"
                          ? "Kedaluwarsa"
                          : payment?.status === "failed"
                            ? "Gagal"
                            : "Belum Dibuat"}
                  </p>
                </div>
                <div>
                  <p className="text-[10px] font-semibold uppercase tracking-wide text-text-muted">
                    Stok FEFO
                  </p>
                  <p
                    className={`mt-0.5 text-[11px] font-bold ${
                      payment?.status === "paid" ? "text-success" : "text-warning"
                    }`}
                  >
                    {payment?.status === "paid" ? "Terpotong" : "Belum Dipotong"}
                  </p>
                </div>
              </div>

              <div className="mt-3.5 rounded-2xl border border-primary-border/60 bg-primary-soft p-4 text-center">
                <p className="text-xs font-medium text-on-primary-container">Total Tagihan</p>
                <p className="mt-1 text-2xl font-bold text-primary">
                  <CurrencyDisplay amount={payment?.amount ?? activeSale.grand_total} />
                </p>
              </div>

              {payment?.status === "paid" ? (
                <div className="mt-4">
                    <SuccessState
                    title="Pembayaran Terverifikasi Lunas"
                    description={
                      cashChangeAmount !== null && payment.payment_method === "cash"
                        ? `Pembayaran tunai diterima pada ${formatDateTimeID(payment.paid_at)}. Kembalian: Rp ${Number(cashChangeAmount).toLocaleString("id-ID")}.`
                        : `Terkonfirmasi pada ${formatDateTimeID(payment.paid_at)}. Stok FEFO telah dikurangi satu kali.`
                    }
                    action={
                      <div className="flex flex-wrap justify-center gap-2">
                        <Button
                          variant="primary"
                          size="sm"
                          onClick={() => void handleOpenReceipt(activeSale.id, true)}
                          leftIcon={<Receipt className="h-4 w-4" />}
                        >
                          Lihat Struk Resmi
                        </Button>
                        <Button
                          variant="outline"
                          size="sm"
                          onClick={() => {
                            setActiveSale(null);
                            setPayment(null);
                          }}
                        >
                          Transaksi Baru
                        </Button>
                      </div>
                    }
                  />
                </div>
              ) : payment ? (
                <div className="mt-4 flex flex-col items-center gap-3">
                  {payment.status === "pending" ? (
                    <>
                      {renderedQrDataUrl || payment.active_attempt?.qr_code_url ? (
                        <div className="rounded-3xl border border-border bg-white p-4 shadow-xs">
                          {/* eslint-disable-next-line @next/next/no-img-element */}
                          <img
                            src={renderedQrDataUrl ?? payment.active_attempt?.qr_code_url ?? ""}
                            alt="Kode QRIS Dinamis Midtrans"
                            className="h-52 w-52 object-contain"
                          />
                        </div>
                      ) : (
                        <Alert
                          tone="info"
                          message="QRIS telah dibuat di backend. Gunakan tombol Periksa Status setelah pelanggan menyelesaikan pembayaran."
                        />
                      )}
                      {payment.active_attempt?.qris_expires_at ? (
                        <div className="flex flex-wrap items-center justify-center gap-2 text-xs text-text-secondary">
                          <span>
                            Berlaku sampai:{" "}
                            <strong className="tabular-nums">
                              {formatDateTimeID(payment.active_attempt.qris_expires_at)}
                            </strong>
                          </span>
                          {qrisSecondsLeft !== null ? (
                            <Badge tone={qrisSecondsLeft === 0 ? "danger" : qrisSecondsLeft <= 120 ? "warning" : "info"}>
                              <Clock className="mr-1 inline h-3 w-3" aria-hidden="true" />
                              {qrisSecondsLeft === 0
                                ? "Waktu Habis"
                                : `Sisa ${formatDuration(qrisSecondsLeft)}`}
                            </Badge>
                          ) : null}
                        </div>
                      ) : null}
                      <ScenarioAlert scenario="payment_unconfirmed" className="w-full" />
                    </>
                  ) : (
                    <Alert
                      tone="danger"
                      title={`Pembayaran berstatus: ${payment.status}`}
                      message="Order belum lunas dan stok tidak dipotong. Anda dapat membuat ulang QRIS untuk order ini atau membatalkan."
                    />
                  )}

                  {isPaymentBusy ? (
                    <OperationStatusBanner
                      tone="info"
                      label="Memverifikasi status pembayaran ke server..."
                      description="Status transaksi selalu mengikuti respons resmi payment gateway backend."
                      className="w-full text-left"
                    />
                  ) : null}

                  <div className="flex w-full flex-wrap justify-center gap-2 pt-2">
                    <Button
                      variant="primary"
                      size="sm"
                      isLoading={isPaymentBusy}
                      onClick={() => void handleCheckPaymentStatus(false)}
                      leftIcon={<RefreshCw className="h-4 w-4" />}
                    >
                      Periksa Status
                    </Button>
                    <Button
                      variant="outline"
                      size="sm"
                      isLoading={isPaymentBusy}
                      onClick={() => void handleCheckPaymentStatus(true)}
                    >
                      Rekonsiliasi
                    </Button>
                    {payment.status === "expired" || payment.status === "failed" ? (
                      <Button
                        variant="secondary"
                        size="sm"
                        isLoading={isPaymentBusy}
                        onClick={() => void handleRetryGenerateQRIS()}
                      >
                        Buat QRIS Ulang
                      </Button>
                    ) : null}
                    {payment.status === "pending" ? (
                      <Button
                        variant="ghost"
                        size="sm"
                        onClick={() => setCancelPaymentOpen(true)}
                        className="text-danger hover:bg-danger-soft"
                        leftIcon={<XCircle className="h-4 w-4" />}
                      >
                        Batalkan
                      </Button>
                    ) : null}
                  </div>
                </div>
              ) : isPaymentBusy ? (
                <div className="mt-4 flex flex-col items-center gap-3">
                  <div className="flex h-60 w-60 items-center justify-center rounded-3xl border border-border bg-surface-subtle p-4">
                    <Skeleton className="h-52 w-52 rounded-2xl" />
                  </div>
                  <OperationStatusBanner
                    tone="info"
                    label="Menyiapkan kode QRIS Dinamis..."
                    description="Menghubungkan status pembayaran resmi dengan backend."
                    className="w-full text-left"
                  />
                </div>
              ) : (
                <div className="mt-4 flex flex-col gap-3">
                  <div className="rounded-2xl border border-border bg-surface-subtle p-3.5">
                    <p className="text-xs font-bold uppercase tracking-wider text-text-secondary">
                      Pembayaran Tunai (Cash)
                    </p>
                    <div className="mt-2.5 flex flex-col gap-2.5">
                      <Input
                        label="Uang Tunai Diterima (Rp)"
                        type="number"
                        min={0}
                        step="100"
                        value={cashReceivedInput}
                        onChange={(e) => setCashReceivedInput(e.target.value)}
                      />
                      <div className="flex flex-wrap gap-1.5">
                        <Button
                          type="button"
                          variant="outline"
                          size="sm"
                          onClick={() =>
                            setCashReceivedInput(String(Number(activeSale.grand_total)))
                          }
                        >
                          Uang Pas
                        </Button>
                        {[20000, 50000, 100000].map((nom) => (
                          <Button
                            key={nom}
                            type="button"
                            variant="ghost"
                            size="sm"
                            onClick={() => setCashReceivedInput(String(nom))}
                          >
                            Rp {nom.toLocaleString("id-ID")}
                          </Button>
                        ))}
                      </div>
                      {Number(cashReceivedInput || 0) >= Number(activeSale.grand_total) ? (
                        <p className="text-xs font-semibold text-success">
                          Kembalian:{" "}
                          <CurrencyDisplay
                            amount={(
                              Number(cashReceivedInput || 0) - Number(activeSale.grand_total)
                            ).toFixed(2)}
                          />
                        </p>
                      ) : (
                        <p className="text-xs text-danger">
                          Nominal uang diterima masih kurang dari total tagihan.
                        </p>
                      )}
                      <Button
                        variant="primary"
                        fullWidth
                        isLoading={isPaymentBusy}
                        disabled={
                          Number(cashReceivedInput || 0) < Number(activeSale.grand_total)
                        }
                        onClick={() => void handleRecordCashPayment()}
                        leftIcon={<Banknote className="h-4 w-4" />}
                      >
                        Terima Pembayaran Tunai
                      </Button>
                    </div>
                  </div>
                  {paymentCapabilities?.qris_enabled !== false ? (
                    <Button
                      variant="outline"
                      fullWidth
                      isLoading={isPaymentBusy}
                      onClick={() => void handleRetryGenerateQRIS()}
                      leftIcon={<CreditCard className="h-4 w-4" />}
                    >
                      Atau Buat QRIS Dinamis
                    </Button>
                  ) : (
                    <p className="text-center text-xs text-text-muted">
                      QRIS Dinamis nonaktif (Midtrans belum terhubung/terverifikasi). Pembayaran Tunai tetap aktif.
                    </p>
                  )}
                </div>
              )}
            </Card>
          ) : null}

          {/* Active Cart Card */}
          <Card
            className={
              isLoadingCatalog || recentSales.length > 0
                ? "flex flex-col"
                : "flex flex-1 flex-col"
            }
          >
            <CardHeader>
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <ShoppingCart className="h-5 w-5 text-primary" />
                  <CardTitle>Keranjang Belanja</CardTitle>
                </div>
                {cart ? (
                  <Badge tone="info">{cart.items.length} item</Badge>
                ) : null}
              </div>
              <CardDescription>
                Periksa kuantitas &amp; harga katalog sebelum konfirmasi checkout.
              </CardDescription>
            </CardHeader>
            <CardContent className="flex flex-1 flex-col">
              {!cart || cart.items.length === 0 ? (
                <EmptyState
                  icon={<ShoppingCart className="h-6 w-6" />}
                  title="Keranjang masih kosong"
                  description="Rekam perintah suara atau pilih produk dari katalog di sebelah kiri."
                  className="flex-1"
                />
              ) : (
                <div className="flex flex-1 flex-col">
                  {validation && !validation.stock_validation.is_valid ? (
                    <ScenarioAlert scenario="insufficient_stock" className="mb-3" />
                  ) : null}
                  {validation && validation.issues.length > 0 ? (
                    <Alert
                      tone="warning"
                      message={validation.issues.map((i) => i.message).join(" • ")}
                      className="mb-3"
                    />
                  ) : null}

                  <ul className="divide-y divide-border">
                    {cart.items.map((item) => (
                      <li key={item.id} className="flex items-center justify-between gap-2 py-3">
                        <div className="min-w-0">
                          <p className="truncate text-sm font-semibold">
                            {item.product_name_snapshot}
                          </p>
                          <p className="text-xs text-text-secondary">
                            <CurrencyDisplay amount={item.unit_price_snapshot} /> &times;{" "}
                            {item.quantity} = <CurrencyDisplay amount={item.subtotal} />
                          </p>
                        </div>
                        <div className="flex shrink-0 items-center gap-1">
                          <button
                            type="button"
                            disabled={isCartBusy}
                            aria-label={`Kurangi ${item.product_name_snapshot}`}
                            onClick={() => void handleUpdateQty(item.id, item.quantity - 1)}
                            className="inline-flex h-8 w-8 items-center justify-center rounded-full border border-border bg-surface hover:bg-surface-subtle cursor-pointer"
                          >
                            <Minus className="h-3.5 w-3.5" />
                          </button>
                          <span className="w-7 text-center text-sm font-semibold tabular-nums">
                            {item.quantity}
                          </span>
                          <button
                            type="button"
                            disabled={isCartBusy}
                            aria-label={`Tambah ${item.product_name_snapshot}`}
                            onClick={() => void handleUpdateQty(item.id, item.quantity + 1)}
                            className="inline-flex h-8 w-8 items-center justify-center rounded-full border border-border bg-surface hover:bg-surface-subtle cursor-pointer"
                          >
                            <Plus className="h-3.5 w-3.5" />
                          </button>
                          <button
                            type="button"
                            disabled={isCartBusy}
                            aria-label={`Hapus ${item.product_name_snapshot}`}
                            onClick={() => void handleUpdateQty(item.id, 0)}
                            className="ml-1 inline-flex h-8 w-8 items-center justify-center rounded-full text-danger hover:bg-danger-soft cursor-pointer"
                          >
                            <Trash2 className="h-3.5 w-3.5" />
                          </button>
                        </div>
                      </li>
                    ))}
                  </ul>

                  <div className="mt-auto pt-4">
                    <div className="flex items-center justify-between rounded-2xl bg-surface-subtle px-4 py-3">
                      <span className="text-sm font-semibold text-text-secondary">Total Belanja</span>
                      <span className="text-xl font-bold text-primary">
                        <CurrencyDisplay amount={cart.grand_total} />
                      </span>
                    </div>

                    <div className="mt-4 flex flex-col gap-2">
                      <Button
                        variant="primary"
                        size="lg"
                        fullWidth
                        isLoading={isCartBusy}
                        onClick={() => void handleValidateBeforeCheckout()}
                        leftIcon={<CheckCircle2 className="h-5 w-5" />}
                      >
                        Validasi FEFO &amp; Konfirmasi Checkout
                      </Button>
                    </div>
                  </div>
                </div>
              )}
            </CardContent>
          </Card>

          {/* Recent Sales (Resume Pending QRIS / View Receipt) */}
          {isLoadingCatalog && recentSales.length === 0 ? (
            <Card className="flex flex-1 flex-col">
              <CardHeader>
                <CardTitle>Transaksi Terakhir</CardTitle>
                <CardDescription>Lanjutkan cek pembayaran QRIS atau cetak struk.</CardDescription>
              </CardHeader>
              <CardContent className="flex-1">
                <div
                  role="status"
                  aria-label="Memuat transaksi terakhir..."
                  className="flex flex-col gap-3"
                >
                  {Array.from({ length: 3 }).map((_, idx) => (
                    <div key={idx} className="flex items-center justify-between gap-2 py-1">
                      <div className="space-y-1.5">
                        <Skeleton className="h-3.5 w-32 rounded-md" />
                        <Skeleton className="h-3 w-40 rounded-md" />
                      </div>
                      <Skeleton className="h-6 w-16 rounded-full" />
                    </div>
                  ))}
                  <span className="sr-only">Memuat transaksi terakhir...</span>
                </div>
              </CardContent>
            </Card>
          ) : recentSales.length > 0 ? (
            <Card className="flex flex-1 flex-col">
              <CardHeader>
                <CardTitle>Transaksi Terakhir</CardTitle>
                <CardDescription>Lanjutkan cek pembayaran QRIS atau cetak struk.</CardDescription>
              </CardHeader>
              <CardContent>
                <ul className="divide-y divide-border">
                  {recentSales.slice(0, 5).map((sale) => (
                    <li
                      key={sale.id}
                      className="flex flex-wrap items-center justify-between gap-2 py-2.5 text-xs"
                    >
                      <div>
                        <p className="font-mono font-semibold text-text-primary">
                          {sale.transaction_number ?? sale.id.slice(0, 8)}
                        </p>
                        <p className="text-text-muted">
                          <CurrencyDisplay amount={sale.grand_total} /> &middot;{" "}
                          {formatDateTimeID(sale.transaction_date)}
                        </p>
                      </div>
                      <div className="flex items-center gap-2">
                        <StatusBadge
                          tone={
                            sale.status === "paid"
                              ? "success"
                              : sale.status === "awaiting_payment"
                                ? "info"
                                : "neutral"
                          }
                          label={sale.status}
                        />
                        {sale.status === "awaiting_payment" ? (
                          <Button
                            variant="outline"
                            size="sm"
                            onClick={() => void handleResumePendingSale(sale)}
                          >
                            Buka QRIS
                          </Button>
                        ) : sale.status === "paid" ? (
                          <Button
                            variant="ghost"
                            size="sm"
                            onClick={() => void handleOpenReceipt(sale.id, true)}
                          >
                            Struk
                          </Button>
                        ) : null}
                      </div>
                    </li>
                  ))}
                </ul>
              </CardContent>
            </Card>
          ) : null}
        </div>
      </div>

      {/* Checkout Confirmation Dialog */}
      <Modal
        open={confirmCheckoutOpen}
        onClose={() => setConfirmCheckoutOpen(false)}
        title="Konfirmasi Transaksi & Pembayaran"
        size="sm"
        footer={
          <div className="flex w-full flex-wrap items-center justify-end gap-2">
            <Button
              variant="outline"
              size="sm"
              onClick={() => setConfirmCheckoutOpen(false)}
              disabled={isCartBusy}
            >
              Batal
            </Button>
            <Button
              type="button"
              variant={paymentCapabilities?.qris_enabled === false ? "primary" : "outline"}
              size="sm"
              isLoading={isCartBusy}
              onClick={() => void handleConfirmCheckoutForCash()}
              leftIcon={<Banknote className="h-4 w-4" />}
            >
              Konfirmasi &amp; Bayar Tunai
            </Button>
            {paymentCapabilities?.qris_enabled !== false ? (
              <Button
                type="button"
                variant="primary"
                size="sm"
                isLoading={isCartBusy}
                onClick={() => void handleConfirmCheckoutAndGenerateQRIS()}
              >
                Ya, Konfirmasi &amp; Buat QRIS
              </Button>
            ) : null}
          </div>
        }
      >
        <p className="text-sm leading-relaxed text-text-secondary">
          {`Konfirmasi pesanan senilai Rp ${Number(cart?.grand_total ?? 0).toLocaleString("id-ID")} (${cart?.items.length ?? 0} jenis item)? Stok hanya akan dipotong setelah pembayaran Tunai atau QRIS terverifikasi lunas oleh backend.`}
        </p>
      </Modal>

      <ConfirmationDialog
        open={cancelPaymentOpen}
        onClose={() => setCancelPaymentOpen(false)}
        onConfirm={handleCancelPayment}
        title="Batalkan Pembayaran QRIS?"
        description="QRIS aktif akan dibatalkan dan reservasi stok akan dilepaskan."
        confirmLabel="Ya, Batalkan"
        tone="danger"
        isLoading={isPaymentBusy}
      />

      {/* Digital Receipt Modal */}
      <Modal
        open={Boolean(receiptModal)}
        onClose={() => setReceiptModal(null)}
        title="Bukti Transaksi Digital"
        description={receiptModal?.store.store_name}
        size="sm"
        footer={
          <div className="flex w-full justify-end gap-2">
            <Button
              variant="outline"
              onClick={() => window.print()}
              leftIcon={<Printer className="h-4 w-4" />}
            >
              Cetak Struk
            </Button>
            <Button variant="primary" onClick={() => setReceiptModal(null)}>
              Tutup
            </Button>
          </div>
        }
      >
        {receiptModal ? (
          <div className="flex flex-col gap-3 text-sm">
            <div className="rounded-2xl bg-surface-subtle p-3 text-xs">
              <p className="font-mono font-bold text-text-primary">
                {receiptModal.transaction_number}
              </p>
              <p className="text-text-secondary">Kasir: {receiptModal.cashier.cashier_name}</p>
              <p className="text-text-secondary">
                Waktu: {formatDateTimeID(receiptModal.paid_at ?? receiptModal.transaction_date)}
              </p>
              <Badge
                tone={receiptModal.is_final_payment_proof ? "success" : "warning"}
                className="mt-1.5"
              >
                {receiptModal.is_final_payment_proof ? "Bukti Lunas Resmi" : "Pratinjau Belum Lunas"}
              </Badge>
            </div>
            <ul className="divide-y divide-border">
              {receiptModal.items.map((line) => (
                <li key={line.line_number} className="flex justify-between py-2">
                  <div>
                    <p className="font-medium">{line.product_name}</p>
                    <p className="text-xs text-text-muted">
                      {line.quantity} {line.unit} &times; <CurrencyDisplay amount={line.unit_price} />
                    </p>
                  </div>
                  <CurrencyDisplay amount={line.subtotal} />
                </li>
              ))}
            </ul>
            <div className="flex justify-between border-t border-border pt-3 text-base font-bold">
              <span>Total</span>
              <CurrencyDisplay amount={receiptModal.grand_total} />
            </div>
          </div>
        ) : null}
      </Modal>
    </div>
  );
}
