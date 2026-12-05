from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import filters, generics, permissions

from Home.models import Books, Issued
from .serializers import (
    BookListSerializer,
    BookSerializer,
    IssuedListSerializer,
    IssuedSerializer,
)


class BookCreate(generics.ListCreateAPIView):
    queryset = Books.objects.all()
    serializer_class = BookSerializer
    permission_classes = [permissions.IsAdminUser]


class BookDetail(generics.RetrieveUpdateDestroyAPIView):
    queryset = Books.objects.all()
    serializer_class = BookSerializer
    lookup_field = "pk"
    permission_classes = [permissions.IsAdminUser]


class BookList(generics.ListAPIView):
    queryset = Books.objects.all()
    serializer_class = BookListSerializer
    permission_classes = [permissions.IsAuthenticated]
    filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    filterset_fields = {
        'book_name': ['icontains', 'exact'],
        'author': ['exact'],
        'genre': ['exact'],
    }
    search_fields = ['book_name', 'author']
    ordering_fields = ['book_name', 'author']


class IssuedCreate(generics.ListCreateAPIView):
    serializer_class = IssuedSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        user = self.request.user
        qs = Issued.objects.select_related('book')
        if user.is_staff or user.is_superuser:
            return qs.all()
        return qs.filter(user=user)

    def perform_create(self, serializer):
        user = self.request.user
        if user.is_staff or user.is_superuser:
            serializer.save()
        else:
            serializer.save(user=user)


class IssuedDetail(generics.RetrieveUpdateDestroyAPIView):
    serializer_class = IssuedSerializer
    lookup_field = "pk"
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        user = self.request.user
        qs = Issued.objects.select_related('book')
        if user.is_staff or user.is_superuser:
            return qs.all()
        return qs.filter(user=user)


class IssuedList(generics.ListAPIView):
    serializer_class = IssuedListSerializer
    permission_classes = [permissions.IsAuthenticated]
    filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    filterset_fields = {
        'user': ['exact'],
        'book': ['exact'],
    }
    ordering_fields = ['user', 'book', 'submit', 'create']

    def get_queryset(self):
        user = self.request.user
        qs = Issued.objects.select_related('book')
        if user.is_staff or user.is_superuser:
            return qs.all()
        return qs.filter(user=user)
