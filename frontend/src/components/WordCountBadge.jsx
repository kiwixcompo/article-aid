import React from 'react';

export default function WordCountBadge({ count, limit }) {
  if (!limit || limit === 0) {
    return (
      <span className="inline-flex items-center rounded-full bg-gray-100 text-gray-600 text-xs px-2.5 py-0.5 font-medium whitespace-nowrap shrink-0">
        {count} words
      </span>
    );
  }

  const ratio = count / limit;

  let colorClasses = 'bg-green-100 text-green-700';
  if (ratio >= 1) {
    colorClasses = 'bg-red-100 text-red-700';
  } else if (ratio >= 0.9) {
    colorClasses = 'bg-amber-100 text-amber-700';
  }

  return (
    <span className={`inline-flex items-center rounded-full text-xs px-2.5 py-0.5 font-medium whitespace-nowrap shrink-0 ${colorClasses}`}>
      {count} / {limit} words
    </span>
  );
}
