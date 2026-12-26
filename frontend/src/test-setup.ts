import "@testing-library/jest-dom";

class TestResizeObserver {
  observe() {}
  unobserve() {}
  disconnect() {}
}

Object.defineProperty(globalThis, "ResizeObserver", { configurable: true, writable: true, value: TestResizeObserver });

// React Flow reads the zoom from the canvas transform, which jsdom does not implement.
class TestDOMMatrix {
  m22 = 1;
}

Object.defineProperty(globalThis, "DOMMatrixReadOnly", { configurable: true, writable: true, value: TestDOMMatrix });
