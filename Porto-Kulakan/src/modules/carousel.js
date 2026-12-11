/**
 * Kulakan Showcase — Features Overview Carousel (Swiper.js)
 */

import Swiper from 'swiper';
import { Navigation, Pagination } from 'swiper/modules';

export function initCarousel() {
  const carouselEl = document.querySelector('.feature-carousel-wrap .swiper');
  if (!carouselEl) return null;

  if (carouselEl.swiper) {
    carouselEl.swiper.destroy(true, true);
  }

  return new Swiper(carouselEl, {
    modules: [Navigation, Pagination],
    slidesPerView: 1.15,
    spaceBetween: 14,
    speed: 640,
    resistanceRatio: 0.65,
    grabCursor: true,
    navigation: {
      nextEl: '#feat-carousel-next',
      prevEl: '#feat-carousel-prev',
    },
    pagination: {
      el: '#feat-carousel-pagination',
      clickable: true,
    },
    breakpoints: {
      560: { slidesPerView: 1.65, spaceBetween: 14 },
      768: { slidesPerView: 2.35, spaceBetween: 16 },
      1080: { slidesPerView: 3.15, spaceBetween: 18 },
    },
  });
}
