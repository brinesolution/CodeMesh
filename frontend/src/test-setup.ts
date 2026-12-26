import "@testing-library/jest-dom";

class TestResizeObserver {
  observe() {}
  unobserve() {}
  disconnect() {}
}

Object.defineProperty(globalThis, "ResizeObserver", { configurable: true, writable: true, value: TestResizeObserver });

class TestDOMMatrix {
  m22 = 1;
}

Object.defineProperty(globalThis, "DOMMatrixReadOnly", { configurable: true, writable: true, value: TestDOMMatrix });
