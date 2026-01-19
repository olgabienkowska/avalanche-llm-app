"""
Local in-memory cache implementation for development.
Falls back to in-memory dict when Redis is not available.
"""
import time
import os
from typing import Dict, Any, Optional, cast, Union
import json
import pandas as pd

class MemoryCache:
    """In-memory cache implementation for local development"""
    
    def __init__(self, default_ttl: int = 86400):  # 24 hours default TTL
        self.default_ttl = default_ttl
        self.cache: Dict[str, tuple[Any, float]] = {}  # Store (value, expiry_time)
        print("✅ Using in-memory cache for local development")
        
    def get(self, key: str) -> Optional[Any]:
        """Get value from cache"""
        if key not in self.cache:
            return None
            
        value, expiry = self.cache[key]
        
        # Check if expired
        if time.time() > expiry:
            del self.cache[key]
            return None
        
        # Convert DataFrame to list of dicts for API compatibility
        if isinstance(value, pd.DataFrame):
            return value.to_dict('records')
            
        return value

    def set(self, key: str, value: Any, ttl: Optional[int] = None) -> None:
        """Set value in cache"""
        # Convert DataFrame to list of dicts for consistent storage
        if isinstance(value, pd.DataFrame):
            value = value.to_dict('records')
        
        expiry_time = time.time() + (ttl or self.default_ttl)
        self.cache[key] = (value, expiry_time)

    def clear(self) -> None:
        """Clear all cache entries"""
        self.cache.clear()

    def size(self) -> int:
        """Get number of cache entries"""
        # Clean up expired entries first
        current_time = time.time()
        expired_keys = [k for k, (_, expiry) in self.cache.items() if current_time > expiry]
        for key in expired_keys:
            del self.cache[key]
        
        return len(self.cache)

# Initialize the cache (use in-memory for local dev)
avalanche_cache = MemoryCache()
