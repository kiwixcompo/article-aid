import React from 'react';
import { AlertTriangle, RotateCcw } from 'lucide-react';

export default class ErrorBoundary extends React.Component {
  constructor(props) {
    super(props);
    this.state = { hasError: false, error: null, errorInfo: null };
  }

  static getDerivedStateFromError(error) {
    return { hasError: true, error };
  }

  componentDidCatch(error, errorInfo) {
    console.error('ErrorBoundary caught error:', error, errorInfo);
    this.setState({ errorInfo });
  }

  handleReset = () => {
    this.setState({ hasError: false, error: null, errorInfo: null });
    this.props.onReset?.();
  };

  render() {
    if (this.state.hasError) {
      if (this.props.fallback) {
        return this.props.fallback;
      }

      return (
        <div className="p-6 bg-red-50 border border-red-200 rounded-2xl text-red-900 space-y-4 max-w-xl mx-auto my-8 shadow-sm">
          <div className="flex items-center gap-3">
            <div className="p-2 rounded-xl bg-red-100 text-red-600">
              <AlertTriangle size={24} />
            </div>
            <div>
              <h3 className="font-bold text-base text-red-900">
                {this.props.title || 'Something went wrong rendering this section'}
              </h3>
              <p className="text-xs text-red-700 mt-0.5">
                The application encountered an unexpected runtime error.
              </p>
            </div>
          </div>

          <div className="p-3 bg-white/80 rounded-xl border border-red-200 font-mono text-xs text-red-800 overflow-x-auto whitespace-pre-wrap max-h-48">
            {this.state.error?.message || String(this.state.error)}
          </div>

          <div className="flex items-center justify-end gap-2 pt-1">
            <button
              onClick={this.handleReset}
              className="inline-flex items-center gap-1.5 px-4 py-2 bg-red-600 hover:bg-red-500 text-white rounded-xl text-xs font-semibold shadow-xs transition"
            >
              <RotateCcw size={13} />
              <span>Try Again</span>
            </button>
          </div>
        </div>
      );
    }

    return this.props.children;
  }
}
